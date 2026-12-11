"""글 작성·수정 중 AI 제안을 요청하는 읽기 전용 API."""
from flask import Blueprint, abort, current_app, jsonify, request

from .editor_ai import SuggestionUnavailable
from .posts_validation import LIMITS

bp = Blueprint("editor_ai", __name__, url_prefix="/api/editor")


@bp.post("/suggest")
def suggest():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) - {"title", "body"}:
        abort(400, description="제목과 본문을 JSON 객체로 보내 주세요.")
    title, body = data.get("title", ""), data.get("body")
    if (not isinstance(title, str) or len(title) > LIMITS["title"]
        or not isinstance(body, str) or not body.strip() or len(body) > LIMITS["body"]):
        abort(400, description="본문은 비어 있지 않은 50000자 이하의 문자열이어야 합니다.")
    suggester = current_app.extensions.get("editor_suggester")
    if suggester is None:
        abort(503, description="AI 제안 기능이 꺼져 있습니다. GEMINI_API_KEY를 설정해 주세요.")
    existing_tags = current_app.extensions["post_store"].list_tags()
    try:
        result = suggester.suggest(title, body, existing_tags)
    except SuggestionUnavailable:
        current_app.logger.exception("글 작성 AI 제안 실패")
        abort(503, description="AI 제안을 지금 만들 수 없습니다. 잠시 후 다시 시도해 주세요.")
    return jsonify({**result, "existing_tags": existing_tags})
