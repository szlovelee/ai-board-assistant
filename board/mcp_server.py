"""게시판 MCP 서버(stdio): save_markdown_note(저장), list_page_flags(기존 Page Flags), search_notes(Notebook 찾기),
get_study_status(학습 상태·요약), summarize_note(Notebook 본문·Sticky Memo 요약) 5개를 노출한다.

실행: 게시판 서버(`.venv/bin/python run.py`, 기본 http://127.0.0.1:5001)를 먼저 켠 뒤 `.venv/bin/python -m board.mcp_server`.
이 프로세스는 Mongo·Chroma·Gemini를 직접 쓰지 않고 실행 중인 게시판 서버의 웹 API만 부른다(같은 색인·그래프 경로).
설정: BOARD_API_URL(로컬 http 원점만, 기본 http://127.0.0.1:5001), BOARD_API_TIMEOUT(초, 기본 120).
stdout은 MCP 프로토콜이 쓰므로 호출 로그(board.mcp)는 stderr로 보낸다.
"""
import json
import logging
import os
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import ValidationError, WithJsonSchema

from .mcp_tools import BoardClient, get_study_status, list_page_flags, log, save_markdown_note, search_notes, summarize_note

# SDK(Pydantic)는 int 인자에 true→1, "5"→5를 바꿔 넣는다. 값은 그대로 받아 search_notes가 정수만 허용하고(오류도 board.mcp 로그),
# 스키마는 정수로 알린다.
StrictLimit = Annotated[Any, WithJsonSchema({"type": "integer", "minimum": 1, "maximum": 50, "default": 10})]


def _reply(result):
    if not result["ok"]:
        raise ToolError(f"{result['error']['code']}: {result['error']['message']}")
    return json.dumps(result, ensure_ascii=False)


class _LoggedFastMCP(FastMCP):
    async def call_tool(self, name, arguments):
        try:
            return await super().call_tool(name, arguments)
        except ToolError as e:
            # SDK(Pydantic) 인자 검증 거부는 도구 본체 밖이라 여기서 기록한다. 입력값이 담긴 오류 문구는 남기지 않는다.
            if isinstance(e.__cause__, ValidationError):
                log.warning("tool=%s status=error code=invalid_input stage=sdk_validation", name)
            raise


def build_server(client):
    server = _LoggedFastMCP("ai-board")

    @server.tool(name="save_markdown_note",
                 description="Markdown 한 건과 클라이언트 에이전트가 추천한 제목·Page Flags(1~3개)를 받아 새 Notebook으로 저장한다. "
                             "저장 전에 list_page_flags를 호출해 현재 이름을 확인하라. 본문을 읽고 짧고 구체적인 제목을 정하라. "
                             "기존 Page Flags 중 주제에 맞는 이름을 우선 쓰고, 충분히 나타내지 못하거나 관련 이름이 없으면 새 이름을 만들어라. "
                             "결정한 값을 title·page_flags에 넣어라. 게시판 서버의 AI 제안은 호출하지 않는다. "
                             "저장 즉시 서버가 RAG 색인과 그래프 계산에 넣는다. 파일 경로나 여러 건은 받지 않는다. "
                             "save_unconfirmed 오류면 다시 호출하기 전에 글이 이미 저장됐는지 확인한다.")
    def save_markdown_note_tool(markdown: str, title: str, page_flags: list[str]) -> str:
        return _reply(save_markdown_note(client, markdown, title, page_flags))

    @server.tool(name="list_page_flags",
                 description="현재 서버에 저장된 Page Flags의 정확한 이름만 반환한다. Markdown 저장 전에 호출해 기존 이름을 본문과 비교하라. "
                             "맞는 기존 이름을 우선 사용하고, 주제를 충분히 나타내지 못하거나 관련 이름이 없으면 새 Page Flag를 만든다. 읽기 전용, AI 호출 없음.")
    def list_page_flags_tool() -> str:
        return _reply(list_page_flags(client))

    @server.tool(name="search_notes",
                 description="Notebook(학습 기록 글)을 키워드(제목·본문·Sticky Memo, 100자 이하)·Page Flags(모두 포함, 최대 3개)·"
                             "기간(date_from/date_to, YYYY-MM-DD KST, 양끝 포함)으로 최신순 검색한다. 조건은 하나 이상 필요하다. "
                             "결과는 id·제목·Page Flags·작성일·Sticky Memo 수·본문 발췌(200자)다. 읽기 전용.")
    def search_notes_tool(keyword: str | None = None, page_flags: list[str] | None = None, date_from: str | None = None,
                          date_to: str | None = None, limit: StrictLimit = 10) -> str:
        return _reply(search_notes(client, keyword, page_flags, date_from, date_to, limit))

    @server.tool(name="get_study_status",
                 description="학습 가이드 형태의 공부 상태: 전체 평균, Page Flags별 평균 점수·상태 수(낮은 순), Notebook별 점수·상태"
                             "(학습 우선순위 순)과 홈 그래프 직접 연결 Notebook 수(graph_links: 본문 유사도 임시 기준, 미색인·그래프 꺼짐은 null), 다음 학습 제안. notebook_id(24자리)를 주면 그 Notebook의 구간 이해도와 "
                             "Sticky Memo 앞부분 발췌와 서버 AI의 Notebook·Sticky Memo 내용 요약(summary, 실패 시 available=false)을 더한다. 점수는 최근 퀴즈 판단 기반이며 "
                             "숙달 증명이 아니다. 읽기 전용.")
    def get_study_status_tool(notebook_id: str | None = None) -> str:
        return _reply(get_study_status(client, notebook_id))

    @server.tool(name="summarize_note",
                 description="Notebook(24자리 ID) 한 건의 본문과 Sticky Memo를 게시판 서버 AI가 함께 읽고 "
                             "본문 요약(notebook_summary)과 Sticky Memo 요약(sticky_memo_summary, 메모가 없으면 null)을 나눠 돌려준다. "
                             "sticky_memo_count는 메모 수다. 요청마다 AI를 1회 부르며 저장하지 않는다(읽기 전용).")
    def summarize_note_tool(notebook_id: str) -> str:
        return _reply(summarize_note(client, notebook_id))

    return server


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")  # stderr
    client = BoardClient(os.environ.get("BOARD_API_URL", "http://127.0.0.1:5001"),
                         float(os.environ.get("BOARD_API_TIMEOUT", "120")))
    build_server(client).run()


if __name__ == "__main__":
    main()
