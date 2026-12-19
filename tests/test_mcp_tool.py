"""MCP 도구 save_markdown_note: 별도 MCP 프로세스는 Mongo·Chroma를 직접 열지 않고, 실행 중인 게시판 서버의
웹과 같은 HTTP 저장 경로(POST /api/posts)를 밟는다. 그래서 저장 직후 RagSync가 같은 서버 프로세스에서
조각·embedding·Chroma를 갱신하고, 그래프 노드·추천 간선 계산에 들어간다. 색인 성공은 GET /api/rag/posts/{id}로 확인한다.

실제 Flask 서버(스레드, 진짜 HTTP)에 가짜 embedding·가짜 LLM을 넣는다. Mongo는 임시 DB, Chroma는 tmp_path만 쓴다.
(이전 직접 저장 방식의 계약: 입력 검증·AI 실패 시 미저장·DB 읽기 실패 정규화·프로토콜 isError는 아래 HTTP 버전으로 옮겼다.)"""
import json
import logging
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import anyio
import pytest
from werkzeug.serving import make_server

from board import create_app
from board.mcp_server import build_server
from board.mcp_tools import BoardClient, BoardConfigError, save_markdown_note

TEST_MONGO_URI = os.environ.get("TEST_MONGO_URI")
needs_mongo = pytest.mark.skipif(not TEST_MONGO_URI, reason="TEST_MONGO_URI 미설정: 실제 MongoDB 테스트 생략")
NOTE = "도입 설명.\n\n# TCP\n세 번의 패킷을 교환한다.\n"
NOTE_TITLE = "TCP 연결"
NOTE_FLAGS = ["네트워크"]


class FakeChat:
    def __init__(self):
        self.calls = 0

    def generate(self, instruction, prompt):
        self.calls += 1
        return json.dumps({"title": "TCP 연결", "tags": [{"name": "네트워크", "evidence": "패킷을 교환"}], "issues": [],
                           "sections": [{"index": 0, "title": "도입"}]}, ensure_ascii=False)


class TopicEmbed:
    """'TCP'가 든 조각은 같은 방향, 아니면 거의 직교: TCP 글끼리 cosine 1.0, TCP-기타 ≈ 0.10 (기준 0.77)."""

    def __init__(self):
        self.fail = False

    def _vec(self, text):
        return [1.0, 0.1, 0.0] if "TCP" in text else [0.0, 1.0, 0.0]

    def documents(self, items):
        if self.fail:
            raise RuntimeError("embedding 장애")
        return [self._vec(text) for _, text in items]

    def query(self, text):
        return self._vec(text)

    def terms(self, texts):
        return [self._vec(t) for t in texts]


def serve(app):
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.port}"


@pytest.fixture
def board(tmp_path):
    db_name = f"ai_board_test_{uuid.uuid4().hex[:8]}"
    embed, chat = TopicEmbed(), FakeChat()
    app = create_app({"MONGO_URI": TEST_MONGO_URI, "MONGO_DB_NAME": db_name, "TESTING": True, "RAG_EMBED": embed,
                      "RAG_CHAT": chat, "RAG_CHROMA_DIR": str(tmp_path / "chroma"), "UPLOAD_DIR": str(tmp_path / "up")})
    server, base = serve(app)
    yield app, base, embed, chat
    server.shutdown()
    mongo = app.extensions["mongo_client"]
    mongo.drop_database(db_name)
    mongo.close()


def posts(app):
    return app.extensions["post_store"].list_summaries()


def call_over_protocol(client, *arguments):
    from mcp.shared.memory import create_connected_server_and_client_session
    server = build_server(client)

    async def run():
        async with create_connected_server_and_client_session(server._mcp_server) as session:
            tools = (await session.list_tools()).tools
            return tools, [await session.call_tool("save_markdown_note", a) for a in arguments]

    return anyio.run(run)


@needs_mongo
def test_mcp_save_goes_through_running_server_to_rag_chunks_and_threshold_graph_links(board, caplog):
    app, base, _, chat = board
    web = app.test_client()
    tcp = web.post("/api/posts", json={"title": "TCP 흐름", "body": "TCP 흐름 제어", "tags": []}).get_json()
    other = web.post("/api/posts", json={"title": "요리", "body": "김치찌개 끓이기", "tags": []}).get_json()

    with caplog.at_level(logging.INFO, logger="board.mcp"):
        tools, (result, bad, missing) = call_over_protocol(BoardClient(base),
            {"markdown": NOTE, "title": NOTE_TITLE, "page_flags": NOTE_FLAGS},
            {"markdown": "  ", "title": NOTE_TITLE, "page_flags": NOTE_FLAGS}, {})
    save_tool = next(t for t in tools if t.name == "save_markdown_note")  # 읽기 도구는 test_mcp_read_tools·test_mcp_summarize
    assert set(save_tool.inputSchema["required"]) == {"markdown", "title", "page_flags"}
    assert "list_page_flags" in save_tool.description and "새 이름" in save_tool.description
    data = json.loads(result.content[0].text)
    assert result.isError is False and data["ok"] is True and chat.calls == 0
    assert bad.isError is True and "invalid_input" in bad.content[0].text and missing.isError is True

    saved = app.extensions["post_store"].get(data["id"])
    assert (saved["title"], saved["body"], saved["tags"], saved["author"]) == ("TCP 연결", NOTE, ["네트워크"], "unknown")
    assert "section_meta" not in saved  # 클라이언트가 주지 않은 AI 구간 제목은 생성하지 않는다
    assert len(posts(app)) == 3  # 그래프 노드(글 목록)에 바로 나타나고 중복 없음

    # 같은 서버 프로세스의 RagSync가 즉시 색인했다: Chroma에 이 글의 조각이 있다.
    got = app.extensions["rag_sync"].index.collection.get(where={"post_id": data["id"]}, include=["metadatas"])
    assert got["ids"] and data["index"] == {"status": "indexed", "chunks": len(got["ids"])}
    # 간선은 본문 벡터 cosine ≥ 0.77인 쌍만: 비슷한 TCP 글과만 잇고, 관계없는 글과는 잇지 않는다.
    assert [link["post_id"] for link in data["graph_links"]] == [tcp["id"]]
    assert data["graph_links"][0]["score"] >= 0.77 and data["min_score"] == 0.77
    links = web.get("/api/graph/links").get_json()["links"]
    assert {frozenset((l["source"], l["target"])) for l in links} == {frozenset((tcp["id"], data["id"]))}
    assert all(other["id"] not in (l["source"], l["target"]) for l in links)
    log = [r.getMessage() for r in caplog.records if r.name == "board.mcp"]
    assert any("status=ok" in m and data["id"] in m and "index=indexed" in m for m in log)
    assert not any("세 번의 패킷" in m for m in log)  # 본문 내용은 로그에 남기지 않는다


@needs_mongo
def test_embedding_failure_keeps_web_contract_post_saved_once_and_index_reported_not_indexed(board):
    app, base, embed, _ = board
    embed.fail = True
    result = save_markdown_note(BoardClient(base), NOTE, NOTE_TITLE, NOTE_FLAGS)
    assert result["ok"] is True and result["index"] == {"status": "not_indexed", "chunks": 0}
    assert result["graph_links"] == []  # 벡터가 없으면 간선도 없다(임의 간선 없음)
    assert len(posts(app)) == 1


@needs_mongo
def test_rag_status_endpoint_reports_current_fingerprint_only(board):
    app, _, _, _ = board
    web = app.test_client()
    post = web.post("/api/posts", json={"title": "TCP", "body": "TCP 본문", "tags": []}).get_json()
    status = web.get(f"/api/rag/posts/{post['id']}").get_json()
    assert status["status"] == "indexed" and status["chunks"] >= 1
    # 저장소만 바꾸고 색인을 갱신하지 않으면 '현재 내용'의 색인이 아니다.
    app.extensions["mongo_client"][app.config["MONGO_DB_NAME"]]["posts"].update_one(
        {"title": "TCP"}, {"$set": {"body": "바뀐 본문"}})
    assert web.get(f"/api/rag/posts/{post['id']}").get_json()["status"] == "stale"
    assert web.get("/api/rag/posts/" + "f" * 24).status_code == 404


@needs_mongo
def test_rag_disabled_server_saves_like_web_and_mcp_reports_index_unknown(tmp_path):
    db_name = f"ai_board_test_{uuid.uuid4().hex[:8]}"
    app = create_app({"MONGO_URI": TEST_MONGO_URI, "MONGO_DB_NAME": db_name, "TESTING": True, "RAG_CHAT": FakeChat()})
    server, base = serve(app)
    try:
        result = save_markdown_note(BoardClient(base), NOTE, NOTE_TITLE, NOTE_FLAGS)
        assert result["ok"] is True and result["index"]["status"] == "unknown" and result["graph_links"] is None
        assert app.test_client().get(f"/api/rag/posts/{result['id']}").status_code == 503
    finally:
        server.shutdown()
        mongo = app.extensions["mongo_client"]
        mongo.drop_database(db_name)
        mongo.close()


@needs_mongo
def test_ai_disabled_server_still_saves_client_metadata(tmp_path):
    db_name = f"ai_board_test_{uuid.uuid4().hex[:8]}"
    app = create_app({"MONGO_URI": TEST_MONGO_URI, "MONGO_DB_NAME": db_name, "TESTING": True})  # AI·RAG 모두 꺼짐
    server, base = serve(app)
    try:
        result = save_markdown_note(BoardClient(base), NOTE, NOTE_TITLE, NOTE_FLAGS)
        assert result["ok"] is True and result["title"] == NOTE_TITLE and result["tags"] == NOTE_FLAGS
        assert len(posts(app)) == 1
    finally:
        server.shutdown()
        mongo = app.extensions["mongo_client"]
        mongo.drop_database(db_name)
        mongo.close()


# --- 실패 경로: 가짜 HTTP 서버(요청 기록) ---------------------------------------------

class Stub:
    """경로별 (상태, 본문, 지연초)를 돌려주고 받은 요청을 기록하는 로컬 HTTP 서버."""

    def __init__(self, routes):
        self.routes, self.requests = routes, []
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def _reply(self):
                length = int(self.headers.get("Content-Length") or 0)
                stub.requests.append((self.command, self.path, self.rfile.read(length)))
                status, body, delay = stub.routes.get((self.command, self.path), (404, {"error": {"message": "없음"}}, 0))
                time.sleep(delay)
                raw = json.dumps(body).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                except OSError:
                    pass

            do_GET = do_POST = _reply

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def test_client_metadata_is_saved_without_server_ai_request():
    stub = Stub({("POST", "/api/posts"): (201, {"id": "p1", "title": "캐시 만료", "tags": ["Redis", "TTL"]}, 0)})
    try:
        result = save_markdown_note(BoardClient(stub.base), NOTE, "캐시 만료", ["Redis", "TTL"])
        assert result["ok"] is True
        assert result["title"] == "캐시 만료" and result["tags"] == ["Redis", "TTL"]
        assert stub.requests[0][:2] == ("POST", "/api/posts")
        assert json.loads(stub.requests[0][2]) == {"title": "캐시 만료", "body": NOTE, "tags": ["Redis", "TTL"]}
        assert all(path != "/api/editor/suggest" for _, path, _ in stub.requests)
    finally:
        stub.close()


def test_mcp_protocol_requires_client_title_and_page_flags():
    stub = Stub({("POST", "/api/posts"): (201, {"id": "p1", "title": NOTE_TITLE, "tags": NOTE_FLAGS}, 0)})
    try:
        tools, (saved, missing) = call_over_protocol(BoardClient(stub.base),
            {"markdown": NOTE, "title": NOTE_TITLE, "page_flags": NOTE_FLAGS}, {"markdown": NOTE})
        schema = next(t for t in tools if t.name == "save_markdown_note").inputSchema
        assert set(schema["required"]) == {"markdown", "title", "page_flags"}
        assert saved.isError is False and json.loads(saved.content[0].text)["ok"] is True
        assert missing.isError is True
        assert [path for _, path, _ in stub.requests] == ["/api/posts", "/api/rag/posts/p1", "/api/graph/posts/p1/links"]
    finally:
        stub.close()


@pytest.mark.parametrize("markdown", ["", "   \n", None, 3, "x" * 50001])
def test_invalid_input_is_rejected_before_any_request(markdown, caplog):
    stub = Stub({})
    try:
        with caplog.at_level(logging.INFO, logger="board.mcp"):
            result = save_markdown_note(BoardClient(stub.base), markdown, NOTE_TITLE, NOTE_FLAGS)
        assert result["ok"] is False and result["error"]["code"] == "invalid_input" and stub.requests == []
        assert any("invalid_input" in r.getMessage() for r in caplog.records if r.name == "board.mcp")
    finally:
        stub.close()


@pytest.mark.parametrize("title,page_flags", [
    ("", NOTE_FLAGS), ("x" * 201, NOTE_FLAGS), (NOTE_TITLE, None), (NOTE_TITLE, []),
    (NOTE_TITLE, ["a", "b", "c", "d"]),
    (NOTE_TITLE, [""]), (NOTE_TITLE, ["x" * 31]),
])
def test_invalid_client_metadata_is_rejected_before_any_request(title, page_flags):
    stub = Stub({})
    try:
        result = save_markdown_note(BoardClient(stub.base), NOTE, title, page_flags)
        assert result["ok"] is False and result["error"]["code"] == "invalid_input"
        assert stub.requests == []
    finally:
        stub.close()


def test_unreachable_server_is_explicit_and_saves_nothing(caplog):
    stub = Stub({})
    base = stub.base
    stub.close()  # 이 포트에는 이제 아무도 듣지 않는다
    with caplog.at_level(logging.INFO, logger="board.mcp"):
        result = save_markdown_note(BoardClient(base), NOTE, NOTE_TITLE, NOTE_FLAGS)
    assert result["ok"] is False and result["error"]["code"] == "server_unavailable"
    assert any("server_unavailable" in r.getMessage() for r in caplog.records if r.name == "board.mcp")


def test_post_timeout_is_unconfirmed_and_not_retried_so_no_duplicate():
    stub = Stub({("POST", "/api/posts"): (201, {"id": "x"}, 2)})
    try:
        result = save_markdown_note(BoardClient(stub.base, timeout=0.3), NOTE, NOTE_TITLE, NOTE_FLAGS)
        assert result["ok"] is False and result["error"]["code"] == "save_unconfirmed"
        assert "다시 시도하기 전에" in result["error"]["message"]
        assert [r[1] for r in stub.requests].count("/api/posts") == 1
    finally:
        stub.close()


def test_post_rejection_is_save_failed_and_not_retried():
    stub = Stub({("POST", "/api/posts"): (503, {"error": {"message": "데이터베이스에 연결할 수 없습니다."}}, 0)})
    try:
        result = save_markdown_note(BoardClient(stub.base), NOTE, NOTE_TITLE, NOTE_FLAGS)
        assert result["ok"] is False and result["error"]["code"] == "save_failed"
        assert [r[1] for r in stub.requests].count("/api/posts") == 1
    finally:
        stub.close()


SAVED = {"id": "p1", "title": "TCP", "tags": []}


@pytest.mark.parametrize("graph,expected", [
    ((200, {"links": [{"post_id": "q", "score": 0.9}], "min_score": 0.77}, 0), [{"post_id": "q", "score": 0.9}]),
    ((404, {"error": {"message": "없음"}}, 0), None),
    ((503, {"error": {"message": "꺼짐"}}, 0), None)])
def test_graph_links_come_from_per_post_endpoint_not_full_graph(graph, expected):
    stub = Stub({("POST", "/api/posts"): (201, SAVED, 0),
                 ("GET", "/api/graph/posts/p1/links"): graph,
                 ("GET", "/api/graph/links"): (200, {"links": [{"source": "p1", "target": "x", "score": 0.99}],
                                                     "min_score": 0.77}, 0)})
    try:
        result = save_markdown_note(BoardClient(stub.base), NOTE, NOTE_TITLE, NOTE_FLAGS)
        assert result["ok"] is True and result["graph_links"] == expected
        assert result["min_score"] == (0.77 if expected is not None else None)
        paths = [r[1] for r in stub.requests]
        assert "/api/graph/posts/p1/links" in paths and "/api/graph/links" not in paths
    finally:
        stub.close()


@pytest.mark.parametrize("url", ["http://example.com:5001", "https://127.0.0.1:5001", "http://10.0.0.5:5001",
                                 "ftp://127.0.0.1", "http://127.0.0.1:5001/api", "http://user@127.0.0.1:5001"])
def test_board_url_must_be_local_plain_http_origin(url):
    with pytest.raises(BoardConfigError):
        BoardClient(url)
    for ok in ("http://127.0.0.1:5001", "http://localhost:5001", "http://[::1]:5001"):
        BoardClient(ok)
