"""AI 도우미 HTTP API: 질문을 검증해 RAG 답변기에 넘기고 상태 코드와 JSON으로 답한다."""
from flask import Blueprint, abort, current_app, jsonify, request

from .posts_validation import ValidationError, validate_question
from .rag_answer import RagUnavailable

bp = Blueprint("rag", __name__, url_prefix="/api/rag")

NOT_CONFIGURED = "AI 도우미가 꺼져 있습니다. 서버에 GEMINI_API_KEY를 설정한 뒤 다시 시작해 주세요."
UNAVAILABLE = "AI 답변을 지금 만들 수 없습니다. 잠시 후 다시 시도해 주세요."


@bp.post("/ask")
def ask():
    try:
        question = validate_question(request.get_json(silent=True))
    except ValidationError as e:
        abort(400, description=str(e))
    answerer = current_app.extensions.get("rag_answerer")
    if answerer is None:
        abort(503, description=NOT_CONFIGURED)
    try:
        return jsonify(answerer.ask_with_general(question))
    except RagUnavailable:
        current_app.logger.exception("RAG 답변 실패")
        abort(503, description=UNAVAILABLE)
