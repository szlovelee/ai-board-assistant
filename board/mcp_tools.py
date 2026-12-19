"""MCP 도구 본체(SDK를 모른다). 실행 중인 게시판 서버의 HTTP 경로만 부른다.

- save_markdown_note: 클라이언트가 정한 제목·Page Flags와 Markdown 한 건을 웹과 같은 경로로 저장(아래 흐름).
- list_page_flags: 저장된 Page Flags 이름만 조회(GET /api/posts/tags, 읽기 전용).
- search_notes: 키워드·Page Flags·기간으로 Notebook 찾기(GET /api/posts/search, 읽기 전용).
- get_study_status: Page Flags별·Notebook별 학습 상태(GET /api/study/status)와, 고른 Notebook이면 구간 이해도·Sticky Memo 발췌
  (GET /api/study/concepts/{id}, /api/posts/{id})와 서버 AI 내용 요약(POST /api/study/concepts/{id}/summary). 저장하지 않는다.

save_markdown_note 흐름:

흐름: MCP 호스트가 제안한 제목·Page Flags를 입력받아 POST /api/posts(웹 '최종 저장'과 같은
posts_service.create_post → RagSync 즉시 색인) → GET /api/rag/posts/{id}(현재 내용의 색인 여부) → GET /api/graph/posts/{id}/links(새 글의 간선).
MCP 프로세스는 Mongo·Chroma·Gemini를 직접 열지 않는다(ARCHITECTURE 6장: 별도 프로세스가 같은 Chroma 폴더를 열지 않는다).

범위: 전달받은 텍스트 한 건만. 파일 스캔·일괄 업로드·Agent 판단은 하지 않는다. 결과는
{"ok": True, id, title, tags, index: {status, chunks}, graph_links, min_score} 또는 {"ok": False, "error": {code, message}}.
호출마다 board.mcp 로그를 남긴다(본문 내용은 남기지 않는다). 저장 요청은 다시 보내지 않는다(응답을 못 받으면 중복 위험).
"""
import json
import logging
import re
import socket
import time
import urllib.error
import urllib.request
from urllib.parse import quote, urlencode, urlsplit

from .posts_validation import SEARCH_MAX_RESULTS, ValidationError, validate_post, validate_search

log = logging.getLogger("board.mcp")
TOOL = "save_markdown_note"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
MAX_RESPONSE = 5 * 1024 * 1024


class BoardConfigError(ValueError):
    """게시판 서버 주소가 로컬 http 원점이 아니다."""


class BoardUnavailable(Exception):
    """연결 자체가 안 됐다(요청이 서버에 닿지 않음)."""


class BoardTimeout(Exception):
    """요청을 보냈지만 제한 시간 안에 응답이 없다(서버가 처리했는지 알 수 없음)."""


class BoardNoResponse(Exception):
    """요청을 보낸 뒤 연결이 끊기는 등 응답을 받지 못했다(서버가 처리했는지 알 수 없음)."""


class BoardClient:
    """로컬 게시판 서버 HTTP 호출. 인증이 없는 로컬 데모라 loopback http 원점만 허용하고 프록시를 쓰지 않는다."""

    def __init__(self, base_url, timeout=120.0):
        parts = urlsplit(base_url)
        if (parts.scheme != "http" or parts.hostname not in LOCAL_HOSTS or parts.username or parts.password
                or parts.path not in ("", "/") or parts.query or parts.fragment):
            raise BoardConfigError("BOARD_API_URL은 로컬 http 원점이어야 합니다(예: http://127.0.0.1:5001).")
        self.base = base_url.rstrip("/")
        self.timeout = timeout
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def request(self, method, path, body=None):
        """(상태 코드, JSON 또는 None). 연결 실패·시간 초과·응답 없음은 각각 예외로 구분한다."""
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", "Accept": "application/json"})
        try:
            with self._opener.open(req, timeout=self.timeout) as res:
                return res.status, _json(res.read(MAX_RESPONSE))
        except urllib.error.HTTPError as e:
            return e.code, _json(e.read(MAX_RESPONSE))
        except urllib.error.URLError as e:
            if isinstance(e.reason, (TimeoutError, socket.timeout)):
                raise BoardTimeout() from e
            if isinstance(e.reason, (ConnectionRefusedError, socket.gaierror)):
                raise BoardUnavailable() from e
            raise BoardNoResponse() from e
        except (TimeoutError, socket.timeout) as e:
            raise BoardTimeout() from e
        except OSError as e:  # 보낸 뒤 끊김(RemoteDisconnected·ConnectionResetError 등)
            raise BoardNoResponse() from e


def _json(raw):
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


def _message(data, default):
    error = data.get("error") if isinstance(data, dict) else None
    return error.get("message") or default if isinstance(error, dict) else default


def _error(code, message, started, tool=TOOL):
    log.warning("tool=%s status=error code=%s ms=%d", tool, code, (time.monotonic() - started) * 1000)
    return {"ok": False, "error": {"code": code, "message": message}}


def _read(client, path, tool, started, failed_code, method="GET"):
    """저장하지 않는 요청: (JSON, None) 또는 (None, 오류 결과). 부작용이 없어 연결 실패·시간 초과도 그냥 멈춘다."""
    try:
        status, data = client.request(method, path)
    except BoardUnavailable:
        return None, _error("server_unavailable", f"게시판 서버({client.base})에 연결할 수 없습니다. 서버를 켠 뒤 다시 시도해 주세요.",
                            started, tool)
    except (BoardTimeout, BoardNoResponse):
        return None, _error("timeout", "게시판 서버 응답을 받지 못했습니다. 잠시 후 다시 시도해 주세요.", started, tool)
    if status == 404:
        return None, _error("not_found", _message(data, "Notebook을 찾을 수 없습니다."), started, tool)
    if status == 400:
        return None, _error("invalid_input", _message(data, "요청이 올바르지 않습니다."), started, tool)
    if status != 200 or not isinstance(data, dict):
        return None, _error(failed_code, _message(data, f"게시판 서버 요청이 실패했습니다(HTTP {status})."), started, tool)
    return data, None


FLAGS_TOOL = "list_page_flags"


def list_page_flags(client):
    """저장 전 기존 이름을 확인하도록 현재 Page Flags 목록만 돌려준다. AI는 부르지 않는다."""
    started = time.monotonic()
    data, failed = _read(client, "/api/posts/tags", FLAGS_TOOL, started, "flags_failed")
    if failed:
        return failed
    names = data.get("page_flags")
    if not isinstance(names, list) or any(not isinstance(name, str) for name in names):
        return _error("flags_failed", "Page Flags 목록 응답 형식이 올바르지 않습니다.", started, FLAGS_TOOL)
    log.info("tool=%s status=ok flags=%d ms=%d", FLAGS_TOOL, len(names), (time.monotonic() - started) * 1000)
    return {"ok": True, "page_flags": names}


SEARCH_TOOL, SEARCH_DEFAULT = "search_notes", 10


def search_notes(client, keyword=None, page_flags=None, date_from=None, date_to=None, limit=SEARCH_DEFAULT):
    """키워드(제목·본문·Sticky Memo)·Page Flags(모두 포함)·기간(KST 날짜, 양끝 포함)으로 Notebook을 최신순으로 찾는다.
    조건은 하나 이상 필요하다. 검증 규칙은 서버와 같은 validate_search를 쓴다."""
    started = time.monotonic()
    if page_flags is not None and not isinstance(page_flags, list):
        return _error("invalid_input", "page_flags는 문자열 목록이어야 합니다.", started, SEARCH_TOOL)
    if type(limit) is not int:  # bool·문자열·실수는 정수로 바꾸지 않고 거부한다
        return _error("invalid_input", f"limit은 1~{SEARCH_MAX_RESULTS} 사이 정수여야 합니다.", started, SEARCH_TOOL)
    params = {k: v for k, v in (("q", [keyword]), ("tag", page_flags or []), ("from", [date_from]), ("to", [date_to]),
                                ("limit", [limit])) if v and v != [None]}
    try:
        criteria = validate_search(params)
    except ValidationError as e:
        return _error("invalid_input", str(e), started, SEARCH_TOOL)
    if not (criteria["q"] or criteria["tags"] or criteria["from"] or criteria["to"]):
        return _error("invalid_input", "keyword·page_flags·date_from·date_to 중 하나 이상을 주세요.", started, SEARCH_TOOL)
    query = [("q", criteria["q"])] if criteria["q"] else []
    query += [("tag", t) for t in criteria["tags"]]
    query += [(k, criteria[k].isoformat()) for k in ("from", "to") if criteria[k]]
    query.append(("limit", criteria["limit"]))
    data, failed = _read(client, "/api/posts/search?" + urlencode(query), SEARCH_TOOL, started, "search_failed")
    if failed:
        return failed
    try:
        notebooks = [{"id": p["id"], "title": p["title"], "page_flags": p["tags"], "created_at": p["created_at"],
                      "sticky_memo_count": p["comment_count"], "excerpt": p["excerpt"]} for p in data["posts"]]
        total = data["total"]
    except (KeyError, TypeError):
        return _error("search_failed", "게시판 서버 응답 형식이 올바르지 않습니다.", started, SEARCH_TOOL)
    log.info("tool=%s status=ok results=%d total=%d ms=%d", SEARCH_TOOL, len(notebooks), total,
             (time.monotonic() - started) * 1000)
    return {"ok": True, "total": total, "notebooks": notebooks}


STATUS_TOOL = "get_study_status"
STATUS_LABEL = {"unchecked": "미확인", "checked": "최근 퀴즈 이해함", "review": "다시 볼 것"}
LEVEL_LABEL = {"incomplete": "미완료", "not_yet": "아직 아님", "partial": "부분 완료", "understood": "이해 완료"}
ADVICE = {"review": "Notebook을 다시 읽고, 기억나는 내용을 먼저 설명한 뒤 퀴즈로 확인해 보세요.",
          "unchecked": "Notebook을 덮고 핵심을 떠올려 본 뒤 퀴즈로 확인해 보세요.",
          "checked": "이미 확인한 Notebook입니다. 시간을 두고 다시 떠올려 보세요."}
NO_FLAGS = "Page Flags 없음"
_OBJECT_ID = re.compile(r"[0-9a-f]{24}")
MEMO_EXCERPT = 160


def _average(scores):
    return round(sum(scores) / len(scores), 1) if scores else None


def get_study_status(client, notebook_id=None):
    """학습 가이드 형태의 상태: 전체 평균, Page Flags별(평균 낮은 순)·Notebook별(학습 우선순위 순) 점수·상태, 다음 학습.
    notebook_id를 주면 그 Notebook의 구간 이해도, Sticky Memo 앞부분 발췌(요약 아님)와 서버 AI의 Notebook·Sticky Memo 내용 요약
(POST /api/study/concepts/{id}/summary, 그 Notebook에만 LLM 1회)을 더한다. notebook_id가 없으면 AI를 부르지 않는다.
    점수·상태는 최근 퀴즈 판단으로 계산한 값이며 Notebook 전체 숙달을 뜻하지 않는다."""
    started = time.monotonic()
    if notebook_id is not None and (not isinstance(notebook_id, str) or not _OBJECT_ID.fullmatch(notebook_id)):
        return _error("invalid_input", "notebook_id는 24자리 16진수 Notebook ID여야 합니다.", started, STATUS_TOOL)
    data, failed = _read(client, "/api/study/status", STATUS_TOOL, started, "status_failed")
    if failed:
        return failed
    try:
        notebooks = [{"id": n["id"], "title": n["title"], "page_flags": n["tags"], "score": n["score"], "status": n["status"],
                      "status_label": STATUS_LABEL[n["status"]], "updated_after_check": n["updated_after_check"]}
                     for n in data["notes"]]
    except (KeyError, TypeError):
        return _error("status_failed", "게시판 서버 응답 형식이 올바르지 않습니다.", started, STATUS_TOOL)
    groups = {}
    for n in notebooks:
        for flag in n["page_flags"] or [None]:
            groups.setdefault(flag, []).append(n)
    flags = [{"name": flag, "label": flag or NO_FLAGS, "notebooks": len(members),
              "average_score": _average([m["score"] for m in members]),
              **{status: sum(m["status"] == status for m in members) for status in STATUS_LABEL}}
             for flag, members in groups.items()]
    flags.sort(key=lambda f: (f["name"] is None, f["average_score"], f["label"]))
    first = notebooks[0] if notebooks else None
    result = {"ok": True, "overall": {"notebooks": len(notebooks), "average_score": _average([n["score"] for n in notebooks])},
              "page_flags": flags, "notebooks": notebooks,
              "next": first and {"id": first["id"], "title": first["title"], "score": first["score"],
                                 "status_label": first["status_label"], "advice": ADVICE[first["status"]]}}
    guide = [f"전체 Notebook {len(notebooks)}개, 평균 학습 점수 {result['overall']['average_score']}"
             if notebooks else "아직 Notebook이 없습니다."]
    if flags and flags[0]["name"] is not None:
        guide.append(f"가장 낮은 Page Flag: {flags[0]['label']} (평균 {flags[0]['average_score']}, Notebook {flags[0]['notebooks']}개)")
    if first:
        guide.append(f"다음 학습: {first['title']} ({first['status_label']}, {round(first['score'])}점) — {ADVICE[first['status']]}")
    result["guide"] = guide
    result["graph"] = _graph_links(client, notebooks)
    if notebook_id:
        result["notebook"], failed = _notebook_detail(client, notebook_id, started)
        if failed:
            return failed
    log.info("tool=%s status=ok notebooks=%d flags=%d detail=%s ms=%d", STATUS_TOOL, len(notebooks), len(flags),
             "yes" if notebook_id else "no", (time.monotonic() - started) * 1000)
    return result


GRAPH_BASIS = "홈 그래프 AI 추천 연결선: 저장된 본문 내용 유사도(임시 기준)로 계산. 중요도·선후 관계가 아니다."


def _graph_links(client, notebooks):
    """Notebook마다 홈 그래프에서 직접 연결된 다른 Notebook 수를 더한다(graph_links·graph_status).
    보조 정보라 실패해도 상태 결과는 그대로 둔다: 그래프를 못 읽으면 unavailable, 벡터 없는 Notebook은 not_indexed(0개가 아님)."""
    try:
        status, data = client.request("GET", "/api/graph/links")
        if status != 200:
            raise ValueError(status)
        pairs = [(link["source"], link["target"]) for link in data["links"]]
        ids, min_score = set(data["vector_post_ids"]), data["min_score"]
    except (BoardUnavailable, BoardTimeout, BoardNoResponse, KeyError, TypeError, ValueError):
        for n in notebooks:
            n.update(graph_links=None, graph_status="unavailable")
        return {"available": False, "basis": GRAPH_BASIS}
    known = {n["id"] for n in notebooks}
    counts = {}
    for a, b in pairs:
        if a in known and b in known:
            counts[a], counts[b] = counts.get(a, 0) + 1, counts.get(b, 0) + 1
    for n in notebooks:
        if n["id"] in ids:
            n.update(graph_links=counts.get(n["id"], 0), graph_status="ok")
        else:
            n.update(graph_links=None, graph_status="not_indexed")
    return {"available": True, "min_score": min_score, "basis": GRAPH_BASIS}


def _notebook_detail(client, notebook_id, started):
    path_id = quote(notebook_id, safe="")
    concept, failed = _read(client, f"/api/study/concepts/{path_id}", STATUS_TOOL, started, "status_failed")
    if failed:
        return None, failed
    post, failed = _read(client, f"/api/posts/{path_id}", STATUS_TOOL, started, "status_failed")
    if failed:
        return None, failed
    try:
        sections = [{"title": s["title"], "score": s["score"], "answered": s["answered"], "level": s["level"],
                     "level_label": LEVEL_LABEL[s["level"]]} for s in concept["sections"]]
        memos = [{"author": c["author"], "created_at": c["created_at"], "excerpt": c["body"][:MEMO_EXCERPT]}
                 for c in post["comments"]]
        detail = {"id": post["id"], "title": post["title"], "page_flags": post["tags"], "score": concept["concept"]["score"],
                  "status_label": STATUS_LABEL[concept["concept"]["status"]], "sections": sections,
                  "sticky_memo_count": len(memos), "sticky_memos": memos}
    except (KeyError, TypeError):
        return None, _error("status_failed", "게시판 서버 응답 형식이 올바르지 않습니다.", started, STATUS_TOOL)
    detail["summary"] = _summary(client, path_id, started)
    return detail, None


def _summary(client, path_id, started):
    """고른 Notebook만 서버 AI 요약을 1회 요청한다. 실패해도 상태 결과는 돌려주고 요약이 없음을 명시한다(발췌로 대신하지 않는다)."""
    data, failed = _read(client, f"/api/study/concepts/{path_id}/summary", STATUS_TOOL, started, "summary_failed", "POST")
    if failed is None:
        try:
            return {"available": True, "generated_by": "ai", "notebook": data["notebook_summary"],
                    "sticky_memos": data["sticky_memo_summary"]}
        except (KeyError, TypeError):
            failed = _error("summary_failed", "요약 응답 형식이 올바르지 않습니다.", started, STATUS_TOOL)
    error = failed["error"]
    if error["code"] not in ("server_unavailable", "timeout"):
        error = {"code": "summary_failed", "message": error["message"]}
    return {"available": False, "error": error}


SUMMARY_TOOL = "summarize_note"


def summarize_note(client, notebook_id):
    """Notebook 본문과 Sticky Memo를 서버 AI로 함께 요약한다(POST /api/study/concepts/{id}/summary, LLM 1회, 저장하지 않음).
    {"ok": True, id, generated_by, notebook_summary, sticky_memo_summary(Sticky Memo 없으면 None), sticky_memo_count}."""
    started = time.monotonic()
    if not isinstance(notebook_id, str) or not _OBJECT_ID.fullmatch(notebook_id):
        return _error("invalid_input", "notebook_id는 24자리 16진수 Notebook ID여야 합니다.", started, SUMMARY_TOOL)
    data, failed = _read(client, f"/api/study/concepts/{notebook_id}/summary", SUMMARY_TOOL, started, "summary_failed",
                         "POST")
    if failed:
        return failed
    notebook, memos, count = data.get("notebook_summary"), data.get("sticky_memo_summary"), data.get("sticky_memo_count")
    if (data.get("post_id") != notebook_id or not isinstance(notebook, str) or not notebook.strip()
            or not (memos is None or isinstance(memos, str)) or type(count) is not int):
        return _error("summary_failed", "요약 응답 형식이 올바르지 않습니다.", started, SUMMARY_TOOL)
    log.info("tool=%s status=ok sticky_memos=%d ms=%d", SUMMARY_TOOL, count, (time.monotonic() - started) * 1000)
    return {"ok": True, "id": notebook_id, "generated_by": "ai", "notebook_summary": notebook,
            "sticky_memo_summary": memos, "sticky_memo_count": count}


def save_markdown_note(client, markdown, title, page_flags):
    started = time.monotonic()
    try:
        fields = validate_post({"title": title, "body": markdown, "tags": page_flags})
    except ValidationError as exc:
        return _error("invalid_input", str(exc), started)
    if not fields["tags"]:
        return _error("invalid_input", "Page Flags를 1~3개 추천해 주세요.", started)

    # 웹 '최종 저장'과 같은 요청: 서버의 create_post가 저장하고 같은 프로세스의 RagSync가 바로 색인한다.
    data = {"title": fields["title"], "body": fields["body"], "tags": fields["tags"]}
    try:
        status, post = client.request("POST", "/api/posts", data)
    except BoardUnavailable:
        return _error("server_unavailable", "저장 직전 게시판 서버 연결이 끊겼습니다. 저장하지 않았습니다.", started)
    except (BoardTimeout, BoardNoResponse):
        # 서버가 이미 저장했을 수 있다. 자동 재시도는 중복 글을 만들 수 있어 하지 않는다.
        return _error("save_unconfirmed", f"저장 응답을 받지 못했습니다. 글이 저장됐을 수 있으니 다시 시도하기 전에 "
                      f"게시판 목록에서 '{data['title']}' 글이 있는지 확인해 주세요.", started)
    if status != 201 or not isinstance(post, dict) or "id" not in post:
        code = "invalid_input" if status in (400, 413) else "save_failed"
        return _error(code, _message(post, f"글을 저장하지 못했습니다(HTTP {status})."), started)

    # 저장은 끝났다. 색인·간선 확인 실패는 저장 결과를 바꾸지 않고 '모름'으로 알린다(웹 저장과 같은 계약).
    index, links, min_score = _index_status(client, post["id"]), None, None
    try:
        status, graph = client.request("GET", f"/api/graph/posts/{quote(post['id'], safe='')}/links")
        if status == 200 and isinstance(graph, dict):
            min_score, links = graph.get("min_score"), graph.get("links", [])
    except (BoardUnavailable, BoardTimeout, BoardNoResponse):
        pass
    log.info("tool=%s status=ok post_id=%s tags=%d index=%s links=%s ms=%d", TOOL, post["id"], len(post["tags"]),
             index["status"], "unknown" if links is None else len(links), (time.monotonic() - started) * 1000)
    return {"ok": True, "id": post["id"], "title": post["title"], "tags": post["tags"], "index": index,
            "graph_links": links, "min_score": min_score}


def _index_status(client, post_id):
    try:
        status, data = client.request("GET", f"/api/rag/posts/{quote(post_id, safe='')}")
    except (BoardUnavailable, BoardTimeout, BoardNoResponse):
        return {"status": "unknown", "chunks": None}
    if status != 200 or not isinstance(data, dict):
        return {"status": "unknown", "chunks": None}  # 503: 서버 RAG 꺼짐
    return {"status": data["status"], "chunks": data["chunks"]}
