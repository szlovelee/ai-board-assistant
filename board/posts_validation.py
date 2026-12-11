"""게시글·note(저장 필드 comments)·AI 도우미 질문 입력 검증. HTTP와 저장소를 모르며, 잘못된 입력은 ValidationError로 알린다."""

# 로그인 연결 전 작성자 기본값. 로그인을 붙이면 이 값 대신 세션 사용자 이름을 넣는 자리다.
DEFAULT_AUTHOR = "unknown"

LIMITS = {"title": 200, "body": 50000, "author": 50, "tag": 30, "tags": 3, "comment": 5000, "question": 1000}

POST_FIELDS = {"title", "body", "author", "tags"}
COMMENT_FIELDS = {"author", "body"}
COMMENT_UPDATE_FIELDS = {"body"}
QUESTION_FIELDS = {"question"}


class ValidationError(ValueError):
    pass


def _object(data, allowed):
    if not isinstance(data, dict):
        raise ValidationError("요청 본문은 JSON 객체여야 합니다.")
    unknown = set(data) - allowed
    if unknown:
        raise ValidationError(f"알 수 없는 필드: {', '.join(sorted(unknown))}")
    return data


def _text(data, field, limit, label):
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{label}은(는) 비어 있지 않은 문자열이어야 합니다.")
    if len(value) > limit:
        raise ValidationError(f"{label}은(는) {limit}자 이하여야 합니다.")
    return value


def _tags(data):
    tags = data.get("tags", [])
    if not isinstance(tags, list) or len(tags) > LIMITS["tags"]:
        raise ValidationError(f"태그는 {LIMITS['tags']}개 이하의 문자열 배열이어야 합니다.")
    result = []
    for tag in tags:
        if not isinstance(tag, str) or not tag.strip() or len(tag.strip()) > LIMITS["tag"]:
            raise ValidationError(f"각 태그는 1~{LIMITS['tag']}자의 문자열이어야 합니다.")
        if tag.strip() not in result:
            result.append(tag.strip())
    return result


def _author(data):
    """화면은 작성자를 보내지 않는다. 키가 없거나 빈 문자열이면 None, 예전 API처럼 주면 검증해서 쓴다.

    명시한 값은 먼저 타입·길이를 검사한다(JSON null·한도 초과 공백은 400).
    """
    if "author" not in data:
        return None
    value = data["author"]
    if not isinstance(value, str):
        raise ValidationError("작성자는 문자열이어야 합니다.")
    if len(value) > LIMITS["author"]:
        raise ValidationError(f"작성자는 {LIMITS['author']}자 이하여야 합니다.")
    return value.strip() or None


def validate_post(data, *, update=False):
    """작성과 수정이 같은 규칙을 쓴다. 본문은 Markdown 원문 그대로 둔다.

    작성자가 없으면 새 글은 DEFAULT_AUTHOR, 수정은 author 키를 빼서 저장된 작성자를 유지한다.
    """
    data = _object(data, POST_FIELDS)
    fields = {
        "title": _text(data, "title", LIMITS["title"], "제목").strip(),
        "body": _text(data, "body", LIMITS["body"], "본문"),
        "tags": _tags(data),
    }
    author = _author(data)
    if author is not None or not update:
        fields["author"] = author or DEFAULT_AUTHOR
    return fields


def validate_post_update(data):
    return validate_post(data, update=True)


def validate_comment(data):
    """화면에서는 note라고 부른다(저장 필드와 API 경로는 comments 그대로)."""
    data = _object(data, COMMENT_FIELDS)
    return {
        "author": _author(data) or DEFAULT_AUTHOR,
        "body": _text(data, "body", LIMITS["comment"], "note").strip(),
    }


def validate_comment_update(data):
    """note 수정은 내용만 바꾼다. 작성자는 바꿀 수 없으므로 author 필드도 거부한다."""
    data = _object(data, COMMENT_UPDATE_FIELDS)
    return {"body": _text(data, "body", LIMITS["comment"], "note").strip()}


def validate_question(data):
    """AI 도우미 질문(/api/rag/ask). 앞뒤 공백을 뺀 문자열을 돌려준다."""
    data = _object(data, QUESTION_FIELDS)
    return _text(data, "question", LIMITS["question"], "질문").strip()
