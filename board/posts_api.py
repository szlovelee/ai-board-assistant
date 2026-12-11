"""게시글 HTTP API: 요청 JSON을 받아 검증·저장소에 넘기고 상태 코드와 JSON으로 답한다."""
from flask import Blueprint, abort, current_app, jsonify, request

from .posts_validation import ValidationError, validate_comment, validate_post, validate_post_update

bp = Blueprint("posts", __name__, url_prefix="/api/posts")

NOT_FOUND = "게시글을 찾을 수 없습니다."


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


@bp.get("")
def list_posts():
    return jsonify(posts=_store().list_summaries())


@bp.get("/<post_id>")
def get_post(post_id):
    return jsonify(_found(_store().get(post_id)))


@bp.post("")
def create_post():
    return jsonify(_store().create(_validated(validate_post))), 201


@bp.put("/<post_id>")
def update_post(post_id):
    # 로그인이 없는 로컬 데모: ID를 아는 누구나 수정할 수 있다(README 제약 참고).
    fields = _validated(validate_post_update)
    return jsonify(_found(_store().update(post_id, fields)))


@bp.delete("/<post_id>")
def delete_post(post_id):
    _found(_store().delete(post_id))
    return "", 204


@bp.post("/<post_id>/comments")
def add_comment(post_id):
    fields = _validated(validate_comment)
    return jsonify(_found(_store().add_comment(post_id, fields))), 201
