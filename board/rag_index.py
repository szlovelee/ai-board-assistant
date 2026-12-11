"""RAG 벡터 색인: 게시글 조각의 embedding을 Chroma에 저장·삭제하고, MongoDB 글 목록과 지문으로 맞춘다.
Flask를 모르며 embedder(documents·query)는 주입받는다. 자동 테스트는 가짜 embedder를 넣는다."""
import logging

import chromadb
from chromadb.config import Settings
from google import genai
from google.genai import types

from .rag_documents import fingerprint, post_to_chunks

COLLECTION = "post_chunks"
BATCH = 100  # shortcut: 요청당 입력 수를 보수적으로 100개로 자른다. 한도가 확인되면 조정
log = logging.getLogger(__name__)


def gemini_client(api_key):
    """글 저장·질문 요청 안에서 부르므로 오래 기다리지 않게: 15초, 재시도 1회(attempts는 첫 요청 포함)."""
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(
        timeout=15_000, retry_options=types.HttpRetryOptions(attempts=2)))


class GeminiEmbedder:
    """Gemini embedding. gemini-embedding-2는 task_type 인자를 받지 않으므로 공식 문서의 입력 형식으로
    문서(title: … | text: …)와 질문(task: question answering | query: …)을 구분한다."""

    def __init__(self, model, dimensions, api_key=None, client=None):
        self._model = model
        self._config = types.EmbedContentConfig(output_dimensionality=dimensions)
        self._client = client or gemini_client(api_key)

    def documents(self, items):
        """items: (글 제목, 조각 글) 목록 → 같은 순서의 벡터 목록."""
        texts = [f"title: {title} | text: {text}" for title, text in items]
        return [v for i in range(0, len(texts), BATCH) for v in self._embed(texts[i:i + BATCH])]

    def query(self, text):
        return self._embed([f"task: question answering | query: {text}"])[0]

    def _embed(self, texts):
        # 문자열 목록을 그대로 넘기면 하나로 합친 벡터 1개가 나온다. 입력마다 Content로 감싸야 따로 나온다.
        contents = [types.Content(parts=[types.Part.from_text(text=t)]) for t in texts]
        res = self._client.models.embed_content(model=self._model, contents=contents, config=self._config)
        vectors = [e.values for e in res.embeddings or []]
        if len(vectors) != len(texts):
            raise RuntimeError(f"embedding 벡터 수가 입력 수와 다르다: 입력 {len(texts)}, 벡터 {len(vectors)}")
        return vectors


def open_index(path, embed):
    """path 폴더의 로컬 Chroma를 연다. 거리 계산은 cosine(점수 = 1 - 거리)."""
    client = chromadb.PersistentClient(path=path, settings=Settings(anonymized_telemetry=False))
    collection = client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"},
                                                 embedding_function=None)
    return RagIndex(collection, embed)


class RagIndex:
    def __init__(self, collection, embed):
        self.collection = collection
        self._embed = embed

    def replace_post(self, post):
        """글의 기존 조각을 지우고 현재 내용으로 다시 만든다.
        embedding이 실패하면 예외가 나가고, 그 글은 다시 색인할 때까지 검색되지 않는다."""
        chunks = post_to_chunks(post)
        self.delete_post(post["id"])
        vectors = self._embed.documents([(c["title"], c["text"]) for c in chunks])
        fp = fingerprint(post)
        self.collection.add(
            ids=[c["id"] for c in chunks],
            embeddings=vectors,
            documents=[c["text"] for c in chunks],
            metadatas=[{"post_id": c["post_id"], "title": c["title"], "fingerprint": fp,
                        "kind": c["kind"], "section": c["section"]} for c in chunks],
        )

    def delete_post(self, post_id):
        self.collection.delete(where={"post_id": post_id})

    def body_vectors(self):
        """저장된 본문 조각 벡터 [(post_id, kind, 벡터)]. embedding을 새로 만들지 않는다."""
        got = self.collection.get(where={"kind": "body"}, include=["embeddings", "metadatas"])
        return [(m["post_id"], m["kind"], v) for v, m in zip(got["embeddings"], got["metadatas"])]

    def search(self, question, k):
        """질문과 가까운 조각 k개(점수 높은 순). 점수 = 1 - cosine 거리."""
        got = self.collection.query(query_embeddings=[self._embed.query(question)], n_results=k,
                                    include=["documents", "metadatas", "distances"])
        # 다른 프로세스가 지운 조각은 실행 중 서버의 결과에 None으로 남을 수 있어 건너뛴다(방어일 뿐, 재색인은 서버를 끄고 한다).
        return [{"post_id": m["post_id"], "title": m["title"], "section": m["section"], "text": doc, "score": 1 - d}
                for doc, m, d in zip(got["documents"][0], got["metadatas"][0], got["distances"][0])
                if doc is not None and m is not None and d is not None]

    def reindex(self, posts):
        """MongoDB 현재 글과 Chroma 지문을 비교한다. MongoDB에만 있으면 색인, 지문이 다르면 재색인,
        Chroma에만 있으면 삭제. 처음 전체 색인도 이 함수로 한다. embedding 실패는 예외로 나간다."""
        indexed = {}
        for meta in self.collection.get(include=["metadatas"])["metadatas"]:
            indexed.setdefault(meta["post_id"], set()).add(meta["fingerprint"])
        stats = {"added": 0, "updated": 0, "deleted": 0, "unchanged": 0}
        for post in posts:
            prints = indexed.pop(post["id"], None)
            if prints == {fingerprint(post)}:
                stats["unchanged"] += 1
                continue
            self.replace_post(post)
            stats["added" if prints is None else "updated"] += 1
        for post_id in indexed:
            self.delete_post(post_id)
            stats["deleted"] += 1
        return stats


class RagSync:
    """글 작성·수정·댓글·삭제 직후 Chroma를 맞춘다. 실패해도 글 API를 막지 않고 로그만 남긴다(재색인이 나중에 맞춘다)."""

    def __init__(self, posts, index):
        self._posts = posts  # get(post_id) → 현재 글 dict 또는 None
        self.index = index

    def post_changed(self, post_id):
        try:
            post = self._posts.get(post_id)
            if post:
                self.index.replace_post(post)
            else:
                self.index.delete_post(post_id)
        except Exception:
            log.exception("RAG 색인 갱신 실패: post_id=%s", post_id)

    def post_deleted(self, post_id):
        try:
            self.index.delete_post(post_id)
        except Exception:
            log.exception("RAG 색인 삭제 실패: post_id=%s", post_id)
