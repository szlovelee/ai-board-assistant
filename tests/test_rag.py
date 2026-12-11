"""RAG 1차(docs/RAG_TESTS.md T01~T19). 가짜 embedding·임시 Chroma 폴더·임시 MongoDB DB만 쓴다."""
import hashlib
import logging
import os
import uuid

import pytest
from google.genai import types

from board import create_app
from board.rag_answer import RagAnswerer
from board.rag_documents import fingerprint, post_to_chunks, post_to_documents
from board.rag_index import GeminiEmbedder, open_index
from board.rendering import render_markdown


def sample_post(**overrides):
    post = {
        "id": "p1",
        "title": "TCP 정리",
        "body": "# 연결\n\n3-way handshake 설명",
        "tags": ["network", "tcp"],
        "comments": [{"author": "student02", "body": "SYN 다음은 SYN-ACK"}],
    }
    post.update(overrides)
    return post


# --- 1. 문서 변환 ---

def test_t01_document_includes_title_body_and_tags():
    body_doc = post_to_documents(sample_post())[0]
    assert body_doc["kind"] == "body"
    for text in ("TCP 정리", "3-way handshake 설명", "network", "tcp"):
        assert text in body_doc["text"], text


def test_t02_comments_keep_author_and_body_linked_to_post():
    comments = [d for d in post_to_documents(sample_post()) if d["kind"] == "comment"]
    assert len(comments) == 1
    assert "student02" in comments[0]["text"] and "SYN 다음은 SYN-ACK" in comments[0]["text"]
    assert comments[0]["post_id"] == "p1"


def test_ai_authored_comment_is_not_reindexed_as_rag_evidence():
    post = sample_post(comments=[{"author": "student02", "body": "사람이 확인한 내용"},
                                 {"author": "AI", "body": "검증 전 일반 설명"}])
    docs = post_to_documents(post)
    assert any("사람이 확인한 내용" in d["text"] for d in docs)
    assert all("검증 전 일반 설명" not in d["text"] for d in docs)
    assert fingerprint(post) == fingerprint(sample_post(comments=[{"author": "student02", "body": "사람이 확인한 내용"}]))


def test_t03_every_document_carries_post_id_and_title():
    docs = post_to_documents(sample_post(comments=[{"author": "a", "body": "x"}, {"author": "b", "body": "y"}]))
    assert len(docs) == 3
    assert all(d["post_id"] == "p1" and d["title"] == "TCP 정리" for d in docs)


@pytest.mark.parametrize("missing", [{"tags": []}, {"comments": []}, {"tags": [], "comments": []}])
def test_t04_post_without_tags_or_comments_converts(missing):
    post = sample_post(**missing)
    docs = post_to_documents(post)
    assert docs[0]["kind"] == "body" and "3-way handshake 설명" in docs[0]["text"]
    assert len(docs) == 1 + len(post["comments"])
    bare = {k: v for k, v in post.items() if k not in missing}  # 저장 문서에 필드 자체가 없는 경우
    assert len(post_to_documents(bare)) == len(docs)


# --- 2. chunk 분할 ---

def para(tag, size=300):
    """size자 문단. tag로 문단마다 다른 내용을 만든다."""
    return (f"[{tag}] " + "가나다라마바사 " * size)[:size - 1] + "."


def body_chunks(body, **post):
    return [c for c in post_to_chunks(sample_post(body=body, comments=[], **post)) if c["kind"] == "body"]


def test_t05_split_by_h1_to_h3_sections():
    body = (f"# A\n\n{para('a')}\n\n## B\n\n{para('b')}\n\n### C\n\n{para('c')}\n\n#### D\n\n{para('d')}\n\n"
            f"```md\n# 코드 안 제목\n```")
    chunks = body_chunks(body)
    assert [c["section"] for c in chunks] == ["A", "B", "C"]
    assert "#### D" in chunks[2]["content"] and "# 코드 안 제목" in chunks[2]["content"]


def test_t06_long_section_splits_at_paragraph_boundaries_within_1200():
    paras = [para(i) for i in range(12)]
    chunks = body_chunks("# 긴 구역\n\n" + "\n\n".join(paras))
    assert len(chunks) > 1
    assert all(len(c["content"]) <= 1200 for c in chunks)
    assert all(c["content"].endswith(tuple(paras)) for c in chunks)  # 문단 중간에서 끝나지 않는다
    assert all(c["section"] == "긴 구역" for c in chunks)


def shared_len(prev, nxt):
    return max((k for k in range(1, min(len(prev), len(nxt)) + 1) if prev.endswith(nxt[:k])), default=0)


def test_t07_consecutive_chunks_overlap_about_200_chars():
    chunks = body_chunks("# 긴 구역\n\n" + "\n\n".join(para(i) for i in range(12)))
    assert len(chunks) > 1
    for prev, nxt in zip(chunks, chunks[1:]):
        assert 150 <= shared_len(prev["content"], nxt["content"]) <= 200


def test_t08_short_section_merges_with_next():
    chunks = body_chunks(f"# 짧은 구역\n\n짧다\n\n# 다음 구역\n\n{para('n')}")
    assert len(chunks) == 1
    assert "짧다" in chunks[0]["content"] and para("n") in chunks[0]["content"]
    assert "구역: 짧은 구역" in chunks[0]["text"] and "# 다음 구역" in chunks[0]["text"]


def test_t09_code_block_up_to_1200_stays_whole():
    # 코드 안의 빈 줄은 문단 경계가 아니다.
    code = "```python\n" + "\n\n".join(f"x{i} = {i}  # 줄 {i}" for i in range(55)) + "\n```"
    assert 800 < len(code) <= 1200
    chunks = body_chunks("# 코드\n\n" + "\n\n".join([para(1), para(2), code, para(3), para(4)]))
    assert len(chunks) > 1
    assert any(code in c["content"] for c in chunks)


def test_t10_every_chunk_has_post_title_and_section_header():
    post = sample_post(body=f"서론 {para('i')}\n\n# A\n\n" + "\n\n".join(para(i) for i in range(6)),
                       comments=[{"author": "c", "body": "댓글"}])
    chunks = post_to_chunks(post)
    assert all(c["text"].startswith("제목: TCP 정리\n") for c in chunks)
    for c in chunks:
        if c["kind"] == "body" and c["section"]:
            assert f"구역: {c['section']}\n" in c["text"]
    assert {c["section"] for c in chunks if c["kind"] == "body"} == {"", "A"}


def test_t11_comment_is_a_separate_chunk_with_same_post_id():
    chunks = post_to_chunks(sample_post())
    comments = [c for c in chunks if c["kind"] == "comment"]
    assert len(comments) == 1 and comments[0]["post_id"] == "p1"
    assert "SYN 다음은 SYN-ACK" in comments[0]["text"]
    assert all("SYN 다음은 SYN-ACK" not in c["text"] for c in chunks if c["kind"] == "body")


def test_t12_same_post_gives_same_chunks_and_fingerprint():
    post = sample_post(body="# A\n\n" + "\n\n".join(para(i) for i in range(8)))
    copy = {**post, "tags": list(post["tags"]), "comments": [dict(c) for c in post["comments"]]}
    assert post_to_chunks(post) == post_to_chunks(copy)
    assert fingerprint(post) == fingerprint(copy)
    assert len({c["id"] for c in post_to_chunks(post)}) == len(post_to_chunks(post))
    # 댓글 추가는 updated_at을 바꾸지 않으므로 지문이 내용 변화를 잡아야 한다.
    assert fingerprint({**post, "comments": post["comments"] + [{"author": "x", "body": "y"}]}) != fingerprint(post)


# --- 3. embedding·Chroma·재색인 ---

class FakeEmbed:
    """Gemini 대신 쓰는 결정적 embedding. 문서 embedding 입력(조각 글)을 기록하고, fail=True면 예외를 낸다."""

    def __init__(self):
        self.calls, self.fail, self.queries, self.fail_query = [], False, [], False

    def documents(self, items):
        texts = [text for _, text in items]
        self.calls.append(texts)
        if self.fail:
            raise RuntimeError("가짜 embedding 실패")
        return [vector(t) for t in texts]

    def query(self, text):
        """같은 글이면 같은 벡터: 조각 글 그대로 물으면 그 조각이 점수 1.0으로 나온다."""
        self.queries.append(text)
        if self.fail_query:
            raise RuntimeError("가짜 질문 embedding 실패")
        return vector(text)


def vector(text):
    return [(b + 1) / 256 for b in hashlib.sha256(text.encode()).digest()[:8]]


@pytest.fixture
def embed():
    return FakeEmbed()


@pytest.fixture
def index(tmp_path, embed):
    return open_index(str(tmp_path / "chroma"), embed)


def stored(index, post_id=None):
    got = index.collection.get(where={"post_id": post_id} if post_id else None, include=["documents", "metadatas"])
    return sorted(zip(got["ids"], got["documents"], got["metadatas"]))


def long_post(post_id, title, n=8):
    return sample_post(id=post_id, title=title, body="# A\n\n" + "\n\n".join(para(f"{post_id}{i}") for i in range(n)))


def test_t13_each_chunk_stores_post_id_title_and_fingerprint(index, embed):
    post = long_post("p1", "TCP 정리")
    index.replace_post(post)
    rows = stored(index)
    chunks = post_to_chunks(post)
    assert len(rows) == len(chunks) > 2
    assert sorted(doc for _, doc, _ in rows) == sorted(c["text"] for c in chunks)
    for _, _, meta in rows:
        assert meta["post_id"] == "p1" and meta["title"] == "TCP 정리" and meta["fingerprint"] == fingerprint(post)
    assert embed.calls == [[c["text"] for c in chunks]]


def test_t14_reindex_adds_post_missing_from_chroma(index, embed):
    p1, p2 = long_post("p1", "하나", 2), long_post("p2", "둘", 2)
    index.replace_post(p1)
    embed.calls.clear()
    assert index.reindex([p1, p2]) == {"added": 1, "updated": 0, "deleted": 0, "unchanged": 1}
    assert {m["fingerprint"] for _, _, m in stored(index, "p2")} == {fingerprint(p2)}
    assert embed.calls == [[c["text"] for c in post_to_chunks(p2)]]


def test_t15_reindex_replaces_chunks_when_fingerprint_differs(index):
    old = long_post("p1", "하나", 8)
    index.replace_post(old)
    new = {**old, "body": "# 새 구역\n\n" + para("new")}
    assert index.reindex([new]) == {"added": 0, "updated": 1, "deleted": 0, "unchanged": 0}
    rows = stored(index, "p1")
    assert [doc for _, doc, _ in rows] == [c["text"] for c in post_to_chunks(new)]
    assert {m["fingerprint"] for _, _, m in rows} == {fingerprint(new)}


def test_t16_reindex_deletes_chunks_of_posts_gone_from_mongo(index, embed):
    p1, p2 = long_post("p1", "하나", 2), long_post("p2", "둘", 2)
    index.replace_post(p1)
    index.replace_post(p2)
    embed.calls.clear()
    assert index.reindex([p1]) == {"added": 0, "updated": 0, "deleted": 1, "unchanged": 1}
    assert stored(index, "p2") == [] and len(stored(index, "p1")) == len(post_to_chunks(p1))
    assert embed.calls == []


def test_t17_reindex_without_changes_calls_no_embedding(index, embed):
    posts = [long_post("p1", "하나"), long_post("p2", "둘", 2)]
    index.reindex(posts)
    before = stored(index)
    embed.calls.clear()
    assert index.reindex(posts) == {"added": 0, "updated": 0, "deleted": 0, "unchanged": 2}
    assert embed.calls == [] and stored(index) == before


class DeletedChunkCollection:
    """다른 프로세스가 지운 조각이 실행 중 서버의 검색 결과에 metadata=None으로 남는 경우(Chroma 1.5.9 재현)."""

    def query(self, **kwargs):
        meta = {"post_id": "p1", "title": "TCP", "section": "연결"}
        return {"ids": [["p1:0", "gone:0", "gone:1", "gone:2"]],
                "documents": [["SYN 조각", None, "지워진 조각", None]],
                "metadatas": [[meta, None, None, meta]],
                "distances": [[0.1, 0.2, 0.3, None]]}


def test_t17b_search_skips_chunks_without_metadata_document_or_distance(embed):
    from board.rag_index import RagIndex
    index = RagIndex(DeletedChunkCollection(), embed)
    hits = index.search("q", 5)
    assert hits == [{"post_id": "p1", "title": "TCP", "section": "연결", "text": "SYN 조각", "score": pytest.approx(0.9)}]
    # 답변까지 이어져도 503(RagUnavailable)이 아니라 남은 조각으로 답한다.
    result = RagAnswerer(index, FakeChat("답"), min_score=0.64).ask("q")
    assert result["grounded"] is True and result["sources"] == [{"id": "p1", "title": "TCP"}]


# --- Gemini embedding 호출 형식 (가짜 client, 외부 호출 없음) ---

class FakeGeminiClient:
    """client.models.embed_content 호출을 기록하고, 받은 Content 개수만큼(또는 vectors_per_call개) 벡터를 돌려준다."""

    def __init__(self, vectors_per_call=None):
        self.calls, self.models, self._n = [], self, vectors_per_call

    def embed_content(self, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        n = len(contents) if self._n is None else self._n
        return types.EmbedContentResponse(embeddings=[types.ContentEmbedding(values=[float(len(self.calls)), float(i)])
                                                      for i in range(n)])


def sent_texts(call):
    return [c.parts[0].text for c in call["contents"]]


def test_gemini_documents_are_sent_one_content_each_with_document_format():
    client = FakeGeminiClient()
    embedder = GeminiEmbedder("gemini-embedding-2", 768, client=client)
    vectors = embedder.documents([("TCP 정리", "제목: TCP 정리\n\n본문"), ("B+ 트리", "리프")])
    assert vectors == [[1.0, 0.0], [1.0, 1.0]]
    [call] = client.calls
    assert call["model"] == "gemini-embedding-2" and call["config"].output_dimensionality == 768
    # 문자열 목록을 그대로 넘기면 하나로 합친 벡터 1개가 나오므로 입력마다 Content로 감싼다(공식 문서).
    assert all(isinstance(c, types.Content) for c in call["contents"])
    assert sent_texts(call) == ["title: TCP 정리 | text: 제목: TCP 정리\n\n본문", "title: B+ 트리 | text: 리프"]


def test_gemini_query_uses_question_answering_task_prefix():
    client = FakeGeminiClient()
    assert GeminiEmbedder("gemini-embedding-2", 768, client=client).query("TCP란?") == [1.0, 0.0]
    assert sent_texts(client.calls[0]) == ["task: question answering | query: TCP란?"]


def test_gemini_documents_are_batched_and_vector_count_is_checked():
    client = FakeGeminiClient()
    items = [("t", f"조각 {i}") for i in range(250)]
    assert len(GeminiEmbedder("m", 768, client=client).documents(items)) == 250
    assert [len(c["contents"]) for c in client.calls] == [100, 100, 50]
    with pytest.raises(RuntimeError, match="벡터"):
        GeminiEmbedder("m", 768, client=FakeGeminiClient(vectors_per_call=1)).documents(items[:2])


def test_rag_turns_on_with_gemini_key_only_outside_tests(monkeypatch, tmp_path):
    base = {"MONGO_URI": "mongodb://127.0.0.1:1", "RAG_CHROMA_DIR": str(tmp_path / "chroma")}
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    off = create_app(base)
    assert "rag_sync" not in off.extensions
    result = off.test_cli_runner().invoke(args=["rag-reindex"])
    assert result.exit_code != 0 and "GEMINI_API_KEY" in result.output
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-used")  # 시작만 확인하고 호출하지 않는다
    on = create_app(base).extensions
    assert "rag_sync" in on and "rag_answerer" in on
    assert "rag_sync" not in create_app({**base, "TESTING": True}).extensions


# --- 6. 저장 시 자동 갱신 (임시 MongoDB DB 필요) ---

TEST_MONGO_URI = os.environ.get("TEST_MONGO_URI")
needs_mongo = pytest.mark.skipif(not TEST_MONGO_URI, reason="TEST_MONGO_URI 미설정: 실제 MongoDB 테스트 생략")


@pytest.fixture
def rag_app(tmp_path, embed):
    db_name = f"ai_board_test_{uuid.uuid4().hex[:8]}"
    app = create_app({"MONGO_URI": TEST_MONGO_URI, "MONGO_DB_NAME": db_name, "TESTING": True,
                      "RAG_EMBED": embed, "RAG_CHROMA_DIR": str(tmp_path / "chroma")})
    yield app
    mongo = app.extensions["mongo_client"]
    mongo.drop_database(db_name)
    mongo.close()


def app_index(app):
    return app.extensions["rag_sync"].index


def assert_matches_current_post(app, post_id):
    """Chroma의 그 글 조각이 API로 읽은 현재 글에서 만든 조각과 같다."""
    post = app.test_client().get(f"/api/posts/{post_id}").get_json()
    rows = stored(app_index(app), post_id)
    assert [doc for _, doc, _ in rows] == sorted(c["text"] for c in post_to_chunks(post))
    assert {m["fingerprint"] for _, _, m in rows} == {fingerprint(post)}


@needs_mongo
def test_t18_create_update_comment_delete_keep_chroma_in_sync(rag_app):
    client = rag_app.test_client()
    created = client.post("/api/posts", json={"title": "TCP", "body": "# 연결\n\n3-way", "tags": ["net"]})
    assert created.status_code == 201
    post_id = created.get_json()["id"]
    assert_matches_current_post(rag_app, post_id)

    assert client.put(f"/api/posts/{post_id}", json={"title": "TCP 수정", "body": "# 종료\n\n4-way"}).status_code == 200
    assert_matches_current_post(rag_app, post_id)
    assert all("3-way" not in doc for _, doc, _ in stored(app_index(rag_app), post_id))

    assert client.post(f"/api/posts/{post_id}/comments", json={"author": "c", "body": "FIN 순서"}).status_code == 201
    assert_matches_current_post(rag_app, post_id)
    assert any("FIN 순서" in doc for _, doc, _ in stored(app_index(rag_app), post_id))

    assert client.delete(f"/api/posts/{post_id}").status_code == 204
    assert stored(app_index(rag_app), post_id) == []


@needs_mongo
def test_note_update_and_delete_keep_chroma_in_sync_and_ai_note_stays_excluded(rag_app):
    client = rag_app.test_client()
    post_id = client.post("/api/posts", json={"title": "TCP", "body": "본문"}).get_json()["id"]
    human = client.post(f"/api/posts/{post_id}/comments", json={"body": "처음 기록"}).get_json()
    ai = client.post(f"/api/posts/{post_id}/comments", json={"author": "AI", "body": "AI 설명"}).get_json()
    docs = lambda: [doc for _, doc, _ in stored(app_index(rag_app), post_id)]

    assert client.put(f"/api/posts/{post_id}/comments/{human['id']}", json={"body": "고친 기록"}).status_code == 200
    assert_matches_current_post(rag_app, post_id)
    assert any("고친 기록" in d for d in docs()) and all("처음 기록" not in d for d in docs())

    # 사람이 AI note를 고쳐도 작성자는 AI로 남고 검색 근거에 들어가지 않는다
    assert client.put(f"/api/posts/{post_id}/comments/{ai['id']}", json={"body": "사람이 고친 AI 설명"}).get_json()["author"] == "AI"
    assert_matches_current_post(rag_app, post_id)
    assert all("AI 설명" not in d for d in docs())

    assert client.delete(f"/api/posts/{post_id}/comments/{human['id']}").status_code == 204
    assert_matches_current_post(rag_app, post_id)
    assert all("고친 기록" not in d for d in docs())


@needs_mongo
def test_t19_embedding_failure_keeps_api_success_logs_and_reindex_repairs(rag_app, embed, caplog):
    client = rag_app.test_client()
    post_id = client.post("/api/posts", json={"title": "B+ 트리", "body": "# 노드\n\n분기"}).get_json()["id"]
    embed.fail = True
    with caplog.at_level(logging.ERROR):
        assert client.put(f"/api/posts/{post_id}", json={"title": "B+ 트리", "body": "# 노드\n\n분할"}).status_code == 200
        assert client.post(f"/api/posts/{post_id}/comments", json={"body": "리프 연결"}).status_code == 201
        created = client.post("/api/posts", json={"title": "실패 중 작성", "body": "본문"})
    assert created.status_code == 201
    failures = [r for r in caplog.records if r.levelno >= logging.ERROR and "RAG" in r.getMessage()]
    assert [post_id in r.getMessage() for r in failures] == [True, True, False]
    assert created.get_json()["id"] in failures[2].getMessage()
    assert client.get(f"/api/posts/{post_id}").get_json()["body"] == "# 노드\n\n분할"
    assert stored(app_index(rag_app), post_id) == []  # 옛 조각을 남기지 않는다: 재색인 전까지 검색되지 않음

    embed.fail = False
    result = rag_app.test_cli_runner().invoke(args=["rag-reindex"])
    assert result.exit_code == 0, result.output
    assert "'added': 2" in result.output
    for pid in (post_id, created.get_json()["id"]):
        assert_matches_current_post(rag_app, pid)


# --- 5. 답변 생성 (가짜 검색·가짜 LLM) ---

class FakeSearch:
    """RagIndex.search 대신 정해 둔 조각을 점수 높은 순으로 돌려준다."""

    def __init__(self, hits, fail=False):
        self.hits, self.fail, self.calls = hits, fail, []

    def search(self, question, k):
        self.calls.append((question, k))
        if self.fail:
            raise RuntimeError("가짜 검색 실패")
        return sorted(self.hits, key=lambda h: -h["score"])[:k]


class FakeChat:
    def __init__(self, answer="가짜 답변", fail=False):
        self.answer, self.fail, self.calls = answer, fail, []

    def generate(self, instruction, prompt):
        self.calls.append((instruction, prompt))
        if self.fail:
            raise RuntimeError("가짜 LLM 실패")
        return self.answer


def hit(post_id, title, score, text=None):
    return {"post_id": post_id, "title": title, "section": "", "score": score,
            "text": text or f"{title} 조각 {score}"}


def test_t20_chunks_below_min_score_are_dropped_one_by_one():
    hits = [hit("p1", "B+ 트리", 0.73), hit("p1", "B+ 트리", 0.70), hit("p2", "RAG", 0.5536)]
    chat = FakeChat()
    result = RagAnswerer(FakeSearch(hits), chat, min_score=0.64).ask("B+ 트리 리프 연결?")
    assert result["sources"] == [{"id": "p1", "title": "B+ 트리"}]
    [(_, prompt)] = chat.calls
    assert "B+ 트리 조각 0.73" in prompt and "B+ 트리 조각 0.7" in prompt
    assert "RAG 조각 0.5536" not in prompt
    assert RagAnswerer(FakeSearch([hit("p1", "t", 0.64)]), FakeChat(), min_score=0.64).ask("q")["grounded"] is True


def test_t21_kept_chunks_grouped_by_post_top_3_by_score():
    hits = [hit("p1", "하나", 0.70), hit("p2", "둘", 0.90), hit("p3", "셋", 0.80), hit("p2", "둘", 0.85),
            hit("p4", "넷", 0.66)]
    search, chat = FakeSearch(hits), FakeChat()
    result = RagAnswerer(search, chat, min_score=0.64).ask("q")
    assert search.calls == [("q", 5)]
    assert [s["id"] for s in result["sources"]] == ["p2", "p3", "p1"]
    prompt = chat.calls[0][1]
    assert "넷 조각" not in prompt  # 참고 글 3개 밖의 조각은 context에 넣지 않는다
    assert prompt.count("둘 조각") == 2


def test_t22_no_kept_chunk_means_no_llm_call_and_grounds_missing_answer():
    chat = FakeChat()
    result = RagAnswerer(FakeSearch([hit("p1", "RAG", 0.5461)]), chat, min_score=0.64).ask("김치찌개?")
    assert chat.calls == []
    assert result["grounded"] is False and result["sources"] == [] and "근거" in result["answer"]
    assert RagAnswerer(FakeSearch([]), chat, min_score=0.64).ask("q")["grounded"] is False
    assert chat.calls == []


def test_t23_llm_gets_only_kept_chunks_and_no_fabrication_instruction():
    hits = [hit("p1", "TCP", 0.80, "제목: TCP\n\nSYN → SYN-ACK → ACK"), hit("p2", "요리", 0.50, "김치찌개 레시피")]
    chat = FakeChat()
    RagAnswerer(FakeSearch(hits), chat, min_score=0.64).ask("3-way handshake?")
    [(instruction, prompt)] = chat.calls
    assert "지어내지" in instruction and "모른다" in instruction and "한국어" in instruction
    assert "SYN → SYN-ACK → ACK" in prompt and "3-way handshake?" in prompt
    assert "김치찌개" not in prompt and "김치찌개" not in instruction


def test_t24_answer_carries_source_post_ids_and_titles():
    hits = [hit("p1", "TCP", 0.80), hit("p2", "소켓", 0.70)]
    result = RagAnswerer(FakeSearch(hits), FakeChat("SYN을 보낸다."), min_score=0.64).ask("q")
    assert result == {"answer": "SYN을 보낸다.", "answer_html": render_markdown("SYN을 보낸다."), "grounded": True,
                      "sources": [{"id": "p1", "title": "TCP"}, {"id": "p2", "title": "소켓"}]}


def test_search_returns_top_k_with_score_one_minus_cosine_distance(index, embed):
    post = long_post("p1", "TCP 정리", 3)
    index.replace_post(post)
    target = post_to_chunks(post)[1]["text"]
    hits = index.search(target, 5)
    assert embed.queries == [target]
    assert len(hits) == len(post_to_chunks(post)) < 5  # 조각이 k보다 적으면 있는 만큼
    assert hits[0]["text"] == target and hits[0]["score"] == pytest.approx(1.0, abs=1e-6)
    assert hits[0]["post_id"] == "p1" and hits[0]["title"] == "TCP 정리"
    assert [h["score"] for h in hits] == sorted((h["score"] for h in hits), reverse=True)


# --- 7. /api/rag/ask (가짜 embedder·가짜 LLM, MongoDB 불필요) ---

@pytest.fixture
def chat():
    return FakeChat("SYN, SYN-ACK, ACK 순서다.")


def ask_app(tmp_path, embed, chat, **config):
    app = create_app({"MONGO_URI": "mongodb://127.0.0.1:1/?serverSelectionTimeoutMS=200", "TESTING": True,
                      "RAG_EMBED": embed, "RAG_CHAT": chat, "RAG_CHROMA_DIR": str(tmp_path / "chroma"), **config})
    post = long_post("p1", "TCP 정리", 3)
    app.extensions["rag_sync"].index.replace_post(post)
    return app, post_to_chunks(post)[0]["text"]  # 조각 글 그대로 물으면 점수 1.0


def test_t25_ask_returns_answer_sources_and_grounded_json(tmp_path, embed, chat):
    app, question = ask_app(tmp_path, embed, chat)
    res = app.test_client().post("/api/rag/ask", json={"question": question})
    assert res.status_code == 200
    assert res.get_json() == {"answer": "SYN, SYN-ACK, ACK 순서다.", "answer_html": "<p>SYN, SYN-ACK, ACK 순서다.</p>\n",
                              "grounded": True, "sources": [{"id": "p1", "title": "TCP 정리"}],
                              "general_answer": "SYN, SYN-ACK, ACK 순서다.",
                              "general_answer_html": "<p>SYN, SYN-ACK, ACK 순서다.</p>\n"}
    # 기준 점수는 설정값이다: 아주 높이면 같은 저장소에서 근거 부족(200)이 된다.
    strict, _ = ask_app(tmp_path / "strict", embed, FakeChat(), RAG_MIN_SCORE=0.9999)
    res = strict.test_client().post("/api/rag/ask", json={"question": "관계없는 질문"})
    assert res.status_code == 200
    body = res.get_json()
    assert body["grounded"] is False and body["sources"] == [] and body["answer"]
    assert body["general_answer"]


def test_general_supplement_is_separate_from_rag_context_and_runs_without_hits():
    chat = FakeChat("일반 설명")
    answerer = RagAnswerer(FakeSearch([]), chat, min_score=0.64)
    result = answerer.ask_with_general("TCP란?")
    assert result["grounded"] is False and result["sources"] == []
    assert result["general_answer"] == "일반 설명"
    assert len(chat.calls) == 1
    instruction, prompt = chat.calls[0]
    assert "검증" in instruction and "게시판" in instruction
    assert "context:" not in prompt and "TCP란?" in prompt


def test_general_failure_keeps_grounded_answer():
    class ChatWithGeneralFailure:
        def __init__(self):
            self.calls = 0

        def generate(self, instruction, prompt):
            self.calls += 1
            if self.calls == 2:
                raise RuntimeError("일반 설명 장애")
            return "노트 근거 답변"

    result = RagAnswerer(FakeSearch([hit("p1", "TCP", 0.8)]), ChatWithGeneralFailure(), min_score=0.64).ask_with_general("TCP?")
    assert result["answer"] == "노트 근거 답변"
    assert result["grounded"] is True and result["sources"] == [{"id": "p1", "title": "TCP"}]
    assert result["general_answer"] == "" and result["general_error"]


@pytest.mark.parametrize("payload", [None, {}, {"question": ""}, {"question": "   "}, {"question": 3},
                                     {"question": None}, {"question": "x" * 1001}, {"question": "q", "x": 1}])
def test_t26_invalid_question_is_400_in_existing_error_format(tmp_path, embed, chat, payload):
    app, _ = ask_app(tmp_path, embed, chat)
    client = app.test_client()
    res = client.post("/api/rag/ask", json=payload) if payload is not None else \
        client.post("/api/rag/ask", data="not json", content_type="text/plain")
    assert res.status_code == 400
    error = res.get_json()["error"]
    assert error["code"] == "Bad Request" and isinstance(error["message"], str) and error["message"]
    assert embed.queries == [] and chat.calls == []


@pytest.mark.parametrize("broken", ["embedding", "llm"])
def test_t27_external_failure_is_503_with_guidance_and_logged(tmp_path, embed, chat, caplog, broken):
    app, question = ask_app(tmp_path, embed, chat)
    if broken == "embedding":
        embed.fail_query = True
    else:
        chat.fail = True
    with caplog.at_level(logging.ERROR):
        res = app.test_client().post("/api/rag/ask", json={"question": question})
    assert res.status_code == 503
    assert "잠시 후 다시" in res.get_json()["error"]["message"]
    assert any("RAG" in r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR)
    # 서버는 계속 응답한다.
    embed.fail_query, chat.fail = False, False
    assert app.test_client().post("/api/rag/ask", json={"question": question}).status_code == 200


def test_t28_rag_off_without_gemini_key_is_503_with_setup_guidance(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    app = create_app({"MONGO_URI": "mongodb://127.0.0.1:1", "TESTING": True})
    res = app.test_client().post("/api/rag/ask", json={"question": "TCP란?"})
    assert res.status_code == 503
    assert "GEMINI_API_KEY" in res.get_json()["error"]["message"]


# --- T31 답변 Markdown 표시 ---

MARKDOWN_ANSWER = ("**굵게** `seq=x`\n\n- 하나\n- 둘\n\n```python\nprint(1)\n```\n\n"
                   "<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>\n\n[x](javascript:alert(1))")


def test_t31_answer_markdown_becomes_html_and_raw_html_is_neutralized_like_posts(tmp_path, embed):
    app, question = ask_app(tmp_path, embed, FakeChat(MARKDOWN_ANSWER))
    body = app.test_client().post("/api/rag/ask", json={"question": question}).get_json()
    html = body["answer_html"]
    assert body["answer"] == MARKDOWN_ANSWER  # 원문도 그대로 준다
    assert "<strong>굵게</strong>" in html and "<code>seq=x</code>" in html and "<li>하나</li>" in html
    assert '<pre class="highlight"' in html or "<pre>" in html
    # 게시글 상세와 같은 변환기: 원문 HTML은 escape, 위험 링크는 링크가 되지 않는다.
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "<img" not in html and 'href="javascript:' not in html
    assert html == render_markdown(MARKDOWN_ANSWER)


def test_t31_ungrounded_answer_also_has_html_and_prompt_allows_markdown():
    chat = FakeChat()
    result = RagAnswerer(FakeSearch([]), chat, min_score=0.64).ask("q")
    assert result["answer_html"] == render_markdown(result["answer"])
    RagAnswerer(FakeSearch([hit("p1", "t", 0.9)]), chat, min_score=0.64).ask("q")
    assert "Markdown 기호" not in chat.calls[0][0]
