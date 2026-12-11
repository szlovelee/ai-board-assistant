"""홈 그래프 HTTP API: 현재 글 목록과 저장된 벡터로 AI 추천 연결(시험 적용)을 요청마다 계산해 돌려준다."""
from flask import Blueprint, abort, current_app, jsonify

from .graph_links import MIN_SCORE, post_vectors, recommend_links

bp = Blueprint("graph", __name__, url_prefix="/api/graph")

NOT_CONFIGURED = "AI 추천 연결이 꺼져 있습니다. 서버에 GEMINI_API_KEY를 설정한 뒤 다시 시작해 주세요."


@bp.get("/links")
def links():
    # Gemini를 부르지 않고 Chroma에 이미 저장된 벡터만 읽는다. 결과는 저장하지 않는다.
    rag = current_app.extensions.get("rag_sync")
    if rag is None:
        abort(503, description=NOT_CONFIGURED)
    post_ids = [p["id"] for p in current_app.extensions["post_store"].list_summaries()]
    vectors = post_vectors(rag.index.body_vectors())
    return jsonify(links=recommend_links(post_ids, vectors), min_score=MIN_SCORE)
