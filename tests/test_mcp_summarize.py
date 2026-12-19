"""MCP 읽기 도구 summarize_note(notebook_id): 과제 8절 summarize_thread(게시글과 댓글 요약)에 대응한다.
게시판 서버의 POST /api/study/concepts/{id}/summary만 HTTP로 부르고(Mongo·Chroma·Gemini 직접 사용 없음), Notebook 본문 요약과
Sticky Memo 요약을 나눠 돌려준다. 실패 경로: 요청을 기록하는 가짜 HTTP 서버. 내용 요약: 격리 Mongo + 가짜 AI(ContentChat)."""
import json
import logging

import pytest

from board.mcp_tools import BoardClient, summarize_note
from test_mcp_read_tools import call
from test_mcp_tool import Stub
from test_notebook_summary import FILLER, board, needs_mongo, summary_calls  # noqa: F401 (board: fixture)

A = "a" * 24
PATH = f"/api/study/concepts/{A}/summary"
SUMMARY = {"post_id": A, "generated_by": "ai", "notebook_summary": "TCP는 연결을 맺고 전송한다.",
           "sticky_memo_summary": "SYN 재전송은 새 연결이 아니다", "sticky_memo_count": 2}


def board_logs(caplog):
    return [r.getMessage() for r in caplog.records if r.name == "board.mcp"]


def test_summarize_note_over_protocol_returns_both_summaries_and_logs_without_content(caplog):
    stub = Stub({("POST", PATH): (200, SUMMARY, 0)})
    try:
        with caplog.at_level(logging.INFO, logger="board.mcp"):
            tools, (result,) = call(BoardClient(stub.base), "summarize_note", {"notebook_id": A})
    finally:
        stub.close()
    assert {t.name for t in tools} == {"save_markdown_note", "list_page_flags", "search_notes", "get_study_status", "summarize_note"}
    assert next(t for t in tools if t.name == "summarize_note").inputSchema["required"] == ["notebook_id"]
    assert result.isError is False
    assert json.loads(result.content[0].text) == {
        "ok": True, "id": A, "generated_by": "ai", "notebook_summary": "TCP는 연결을 맺고 전송한다.",
        "sticky_memo_summary": "SYN 재전송은 새 연결이 아니다", "sticky_memo_count": 2}
    assert [(m, p) for m, p, _ in stub.requests] == [("POST", PATH)]
    log = board_logs(caplog)
    assert len(log) == 1 and "tool=summarize_note status=ok" in log[0] and "sticky_memos=2" in log[0]
    assert "TCP" not in log[0] and "SYN" not in log[0]


@pytest.mark.parametrize("notebook_id", ["", "abc", "A" * 24, "g" * 24, "a" * 25, "../" + "a" * 21, 3, None])
def test_summarize_note_rejects_bad_id_before_any_request(notebook_id, caplog):
    stub = Stub({})
    try:
        with caplog.at_level(logging.INFO, logger="board.mcp"):
            result = summarize_note(BoardClient(stub.base), notebook_id)
    finally:
        stub.close()
    assert result["ok"] is False and result["error"]["code"] == "invalid_input" and stub.requests == []
    assert any("tool=summarize_note status=error code=invalid_input" in m for m in board_logs(caplog))


@pytest.mark.parametrize("reply,code", [
    ((404, {"error": {"message": "Notebook을 찾을 수 없습니다."}}, 0), "not_found"),
    ((400, {"error": {"message": "글 ID가 올바르지 않습니다."}}, 0), "invalid_input"),
    ((503, {"error": {"message": "Notebook 요약을 지금 만들 수 없습니다."}}, 0), "summary_failed"),
    ((200, {"post_id": A, "notebook_summary": "x"}, 0), "summary_failed"),  # 필드 누락
    ((200, {**SUMMARY, "notebook_summary": ""}, 0), "summary_failed"),
    ((200, {**SUMMARY, "sticky_memo_summary": 3}, 0), "summary_failed"),
    ((200, {**SUMMARY, "sticky_memo_count": "2"}, 0), "summary_failed"),
    ((200, {**SUMMARY, "post_id": "b" * 24}, 0), "summary_failed"),  # 다른 Notebook의 요약
    ((200, [], 0), "summary_failed")])
def test_summarize_note_maps_server_errors_and_malformed_replies(reply, code, caplog):
    stub = Stub({("POST", PATH): reply})
    try:
        with caplog.at_level(logging.INFO, logger="board.mcp"):
            result = summarize_note(BoardClient(stub.base), A)
    finally:
        stub.close()
    assert result["ok"] is False and result["error"]["code"] == code
    if reply[0] != 200:
        assert reply[1]["error"]["message"] in result["error"]["message"]
    assert any(f"tool=summarize_note status=error code={code}" in m for m in board_logs(caplog))


def test_summarize_note_protocol_error_is_tool_error():
    stub = Stub({("POST", PATH): (503, {"error": {"message": "꺼짐"}}, 0)})
    try:
        _, (result,) = call(BoardClient(stub.base), "summarize_note", {"notebook_id": A})
    finally:
        stub.close()
    assert result.isError is True and "summary_failed" in result.content[0].text


def test_summarize_note_reports_unreachable_server_and_timeout():
    stub = Stub({})
    base = stub.base
    stub.close()
    assert summarize_note(BoardClient(base), A)["error"]["code"] == "server_unavailable"
    slow = Stub({("POST", PATH): (200, SUMMARY, 2)})
    try:
        assert summarize_note(BoardClient(slow.base, timeout=0.3), A)["error"]["code"] == "timeout"
    finally:
        slow.close()


@needs_mongo
def test_summarize_note_summarizes_actual_body_and_sticky_memos_through_running_server(board, caplog):  # noqa: F811
    """가짜 AI는 본문 내용(연결/비연결)과 Sticky Memo 뒤쪽의 '최종 결론:'에 따라 요약을 바꾼다. 한쪽만 보내면 실패한다."""
    app, base, chat = board
    web = app.test_client()
    a = web.post("/api/posts", json={"title": "전송", "body": FILLER + "핵심: 연결형 3-way handshake", "tags": []}).get_json()
    web.post(f"/api/posts/{a['id']}/comments", json={"author": "me", "body": "첫 메모"})
    web.post(f"/api/posts/{a['id']}/comments", json={"author": "me", "body": FILLER + "최종 결론: SYN 재전송은 새 연결이 아니다."})
    chat.calls.clear()

    with caplog.at_level(logging.INFO, logger="board.mcp"):
        _, (result,) = call(BoardClient(base), "summarize_note", {"notebook_id": a["id"]})
    data = json.loads(result.content[0].text)
    assert result.isError is False and data == {
        "ok": True, "id": a["id"], "generated_by": "ai", "notebook_summary": "TCP는 연결을 맺고 전송한다.",
        "sticky_memo_summary": "SYN 재전송은 새 연결이 아니다", "sticky_memo_count": 2}
    assert len(summary_calls(chat)) == 1
    assert not any("handshake" in m or "SYN" in m for m in board_logs(caplog))

    # 같은 제목에서 본문만 바꾸면 본문 요약이 바뀌고, Sticky Memo 요약은 유지된다.
    web.put(f"/api/posts/{a['id']}", json={"title": "전송", "body": "비연결 데이터그램만", "tags": []})
    changed = summarize_note(BoardClient(base), a["id"])
    assert changed["notebook_summary"] == "UDP는 비연결 전송이다." and changed["sticky_memo_summary"] == data["sticky_memo_summary"]

    missing = summarize_note(BoardClient(base), "f" * 24)
    assert missing["ok"] is False and missing["error"]["code"] == "not_found"
