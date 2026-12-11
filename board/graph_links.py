"""홈 그래프 AI 추천 연결(시험 적용): 저장된 본문 조각 벡터로 글끼리 내용 유사도를 계산한다.
Flask·DB를 모르며 결과를 저장하지 않는다. 연결 이유 설명이나 LLM 판단은 없다."""
import math

# 시험 기준값: 가장 비슷한 글과의 cosine 점수가 이보다 낮으면 잇지 않는다. 기준을 바꿀 때는 이 값만 고친다.
MIN_SCORE = 0.80


def post_vectors(rows):
    """(post_id, kind, 벡터) 목록 → 글별 본문(kind=body) 조각 벡터 평균. 댓글 조각은 쓰지 않는다."""
    grouped = {}
    for post_id, kind, vector in rows:
        if kind == "body":
            grouped.setdefault(post_id, []).append([float(x) for x in vector])
    return {pid: [sum(col) / len(vs) for col in zip(*vs)] for pid, vs in grouped.items()}


def _unit(vector):
    norm = math.sqrt(sum(x * x for x in vector))
    return [x / norm for x in vector] if norm else None


def recommend_links(post_ids, vectors, min_score=MIN_SCORE):
    """각 글을 가장 비슷한 글 하나와 잇고, 양쪽에서 같은 쌍이 나오면 하나로 합친다.

    post_ids에 있고 벡터가 있는 글만 쓴다. 점수 높은 순 [{source, target, score}].
    """
    units = {pid: u for pid in dict.fromkeys(post_ids) if pid in vectors and (u := _unit(vectors[pid]))}
    links = {}
    for a, ua in units.items():
        best, best_score = None, -math.inf
        for b, ub in units.items():
            if b != a and (score := sum(x * y for x, y in zip(ua, ub))) > best_score:
                best, best_score = b, score
        if best is not None and best_score >= min_score:
            links.setdefault(frozenset((a, best)), (a, best, best_score))
    return [{"source": a, "target": b, "score": round(s, 4)}
            for a, b, s in sorted(links.values(), key=lambda link: -link[2])]
