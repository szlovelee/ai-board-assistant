"""홈 그래프 AI 추천 연결(시험 적용): 저장된 본문 조각 벡터만으로 계산하고 Gemini·DB 쓰기는 하지 않는다."""
import math

import pytest

from board import create_app
from board.graph_links import MIN_SCORE, post_vectors, recommend_links
from board.rag_index import open_index


def unit(deg):
    """각도(도)로 만든 2차원 단위 벡터: 두 벡터의 cosine = cos(각도 차)."""
    return [math.cos(math.radians(deg)), math.sin(math.radians(deg))]


def deg_for(score):
    return math.degrees(math.acos(score))


def pairs(links):
    return {frozenset((link["source"], link["target"])) for link in links}


# --- 연결 규칙 ---

def test_each_post_links_to_its_most_similar_post_and_mutual_pairs_merge():
    vectors = {"a": unit(0), "b": unit(10), "c": unit(30), "d": unit(80), "e": unit(85)}
    links = recommend_links(["a", "b", "c", "d", "e"], vectors, min_score=0)
    # a↔b는 서로 가장 비슷해 선 하나, c→b, d↔e
    assert pairs(links) == {frozenset("ab"), frozenset("bc"), frozenset("de")}
    assert len(links) == 3
    ab = next(link for link in links if pairs([link]) == {frozenset("ab")})
    assert ab["score"] == pytest.approx(math.cos(math.radians(10)), abs=1e-4)
    assert [link["score"] for link in links] == sorted((link["score"] for link in links), reverse=True)


def test_best_match_below_threshold_is_not_linked_and_threshold_itself_is_included():
    vectors = {"a": unit(0), "b": unit(deg_for(0.70) - 0.01), "c": unit(180)}
    links = recommend_links(["a", "b", "c"], vectors, min_score=0.70)
    assert pairs(links) == {frozenset("ab")}  # c의 가장 비슷한 글도 기준 미만이라 선 없음
    assert recommend_links(["a", "b"], {"a": unit(0), "b": unit(deg_for(0.69))}, min_score=0.70) == []


def test_default_threshold_is_080_so_weak_best_matches_stay_apart():
    # 실제 점수 분포(LLM–RAG 0.83, 나머지 0.69~0.75)에서 강한 쌍 하나만 남는다.
    assert MIN_SCORE == 0.80
    vectors = {"llm": unit(0), "rag": unit(deg_for(0.83)), "tcp": unit(-deg_for(0.75)), "btree": unit(-deg_for(0.75) - deg_for(0.79))}
    assert pairs(recommend_links(["llm", "rag", "tcp", "btree"], vectors)) == {frozenset(("llm", "rag"))}
    assert pairs(recommend_links(["a", "b"], {"a": unit(0), "b": unit(deg_for(0.80) - 0.01)})) == {frozenset("ab")}


def test_posts_without_vectors_or_missing_from_post_list_are_excluded():
    vectors = {"a": unit(0), "gone": unit(1), "b": unit(30), "zero": [0.0, 0.0]}
    links = recommend_links(["a", "b", "novec", "zero"], vectors, min_score=0)
    assert pairs(links) == {frozenset("ab")}  # 목록에 없는 gone이 더 가까워도 쓰지 않는다
    assert recommend_links(["a"], vectors, min_score=0) == []


def test_post_vector_is_mean_of_body_chunks_only():
    rows = [("a", "body", [1.0, 0.0]), ("a", "body", [0.0, 1.0]), ("a", "comment", [-5.0, -5.0]), ("b", "comment", [1.0, 0.0])]
    assert post_vectors(rows) == {"a": [0.5, 0.5]}


# --- 저장된 Chroma 벡터 읽기 ---

class NoCallEmbed:
    """Gemini 대신: 호출되면 실패한다(연결 계산은 embedding을 새로 만들지 않는다)."""

    def documents(self, items):
        raise AssertionError("embedding 호출 금지")

    def query(self, text):
        raise AssertionError("embedding 호출 금지")


def add_chunks(index, rows):
    index.collection.add(ids=[f"{pid}-{i}" for i, (pid, _, _) in enumerate(rows)], embeddings=[v for _, _, v in rows],
                         documents=["x"] * len(rows),
                         metadatas=[{"post_id": pid, "kind": kind, "title": pid, "fingerprint": "f", "section": ""}
                                    for pid, kind, _ in rows])


def test_body_vectors_reads_stored_body_chunks_without_embedding(tmp_path):
    index = open_index(str(tmp_path / "chroma"), NoCallEmbed())
    add_chunks(index, [("a", "body", [1.0, 0.0]), ("a", "comment", [0.0, 1.0]), ("b", "body", [0.0, 1.0])])
    rows = sorted((pid, kind, [float(x) for x in v]) for pid, kind, v in index.body_vectors())
    assert rows == [("a", "body", [1.0, 0.0]), ("b", "body", [0.0, 1.0])]


# --- API ---

class FakeStore:
    def __init__(self, ids):
        self.ids = ids

    def list_summaries(self):
        return [{"id": i} for i in self.ids]


def graph_app(tmp_path, ids, rows):
    app = create_app({"MONGO_URI": "mongodb://127.0.0.1:1", "TESTING": True, "RAG_EMBED": NoCallEmbed(),
                      "RAG_CHROMA_DIR": str(tmp_path / "chroma")})
    app.extensions["post_store"] = FakeStore(ids)
    add_chunks(app.extensions["rag_sync"].index, rows)
    return app


def test_links_api_returns_links_for_current_posts_from_stored_vectors(tmp_path):
    rows = [("a", "body", unit(0)), ("b", "body", unit(20)), ("b", "comment", unit(90)),
            ("c", "body", unit(120)), ("deleted", "body", unit(1))]
    app = graph_app(tmp_path, ["a", "b", "c", "novec"], rows)
    before = app.extensions["rag_sync"].index.collection.count()
    res = app.test_client().get("/api/graph/links")
    assert res.status_code == 200
    data = res.get_json()
    assert set(data) == {"links", "min_score"} and data["min_score"] == MIN_SCORE
    assert len(data["links"]) == 1  # a–b 0.94, c는 가장 비슷한 b와도 0.80 미만
    link = data["links"][0]
    assert set(link) == {"source", "target", "score"}
    assert {link["source"], link["target"]} == {"a", "b"}
    assert link["score"] == pytest.approx(math.cos(math.radians(20)), abs=1e-4)
    assert app.extensions["rag_sync"].index.collection.count() == before  # 계산 결과를 저장하지 않는다


def test_links_api_without_rag_is_503_json():
    app = create_app({"MONGO_URI": "mongodb://127.0.0.1:1", "TESTING": True})
    res = app.test_client().get("/api/graph/links")
    assert res.status_code == 503 and res.get_json()["error"]["message"]
