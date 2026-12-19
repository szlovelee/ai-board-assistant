"""게시글 HTTP API: 요청 JSON을 받아 검증·저장소에 넘기고 상태 코드와 JSON으로 답한다."""
from flask import Blueprint, abort, current_app, jsonify, request

from .posts_service import create_post as create_post_record, update_post as update_post_record
from .posts_validation import ValidationError, validate_comment, validate_comment_update, validate_search

bp = Blueprint("posts", __name__, url_prefix="/api/posts")

NOT_FOUND = "Notebook을 찾을 수 없습니다."
NOTE_NOT_FOUND = "Sticky Memo를 찾을 수 없습니다."


def _store():
    return current_app.extensions["post_store"]


def _validated(validate):
    try:
        return validate(request.get_json(silent=True))
    except ValidationError as e:
        abort(400, description=str(e))


def _found(result):
    if not result:
        abort(404, description=NOT_FOUND)
    return result


def _sync_rag(post_id, deleted=False):
    """RAG가 켜져 있으면 저장 직후 색인을 맞춘다. 실패는 RagSync가 로그로만 남긴다."""
    rag = current_app.extensions.get("rag_sync")
    if rag is None:
        return
    if deleted:
        rag.post_deleted(post_id)
    else:
        rag.post_changed(post_id)


@bp.get("")
def list_posts():
    return jsonify(posts=_store().list_summaries())


@bp.get("/search")
def search_posts():
    """키워드·Page Flags·기간 검색(MCP search_notes용). 읽기 전용이며 RAG·LLM을 부르지 않는다."""
    criteria = _validated(lambda _: validate_search(request.args.to_dict(flat=False)))
    total, posts = _store().search(criteria["q"], criteria["tags"], criteria["from"], criteria["to"], criteria["limit"])
    return jsonify(total=total, posts=posts)


@bp.get("/tags")
def list_page_flags():
    """현재 저장된 Page Flags 이름만 반환한다. MCP 클라이언트의 추천 전에 읽는다."""
    return jsonify(page_flags=_store().list_tags())


@bp.get("/<post_id>")
def get_post(post_id):
    return jsonify(_found(_store().get(post_id)))


@bp.post("")
def create_post():
    post = _validated(lambda data: create_post_record(_store(), current_app.extensions.get("rag_sync"), data))
    return jsonify(post), 201


@bp.put("/<post_id>")
def update_post(post_id):
    # 로그인이 없는 로컬 데모: ID를 아는 누구나 수정할 수 있다(README 제약 참고).
    post = _validated(lambda data: update_post_record(_store(), current_app.extensions.get("rag_sync"), post_id, data))
    return jsonify(_found(post))


@bp.delete("/<post_id>")
def delete_post(post_id):
    _found(_store().delete(post_id))
    _sync_rag(post_id, deleted=True)
    return "", 204


@bp.post("/<post_id>/comments")
def add_comment(post_id):
    fields = _validated(validate_comment)
    comment = _found(_store().add_comment(post_id, fields))
    _sync_rag(post_id)
    return jsonify(comment), 201


def _comment_found(post_id, result):
    if not result:
        abort(404, description=NOTE_NOT_FOUND if _store().get(post_id) else NOT_FOUND)
    return result


@bp.put("/<post_id>/comments/<comment_id>")
def update_comment(post_id, comment_id):
    # 작성자는 바꾸지 않는다: AI note는 사람이 고쳐도 AI로 남아 RAG 근거에서 계속 빠진다.
    fields = _validated(validate_comment_update)
    comment = _comment_found(post_id, _store().update_comment(post_id, comment_id, fields))
    _sync_rag(post_id)
    return jsonify(comment)


@bp.delete("/<post_id>/comments/<comment_id>")
def delete_comment(post_id, comment_id):
    _comment_found(post_id, _store().delete_comment(post_id, comment_id))
    _sync_rag(post_id)
    return "", 204
