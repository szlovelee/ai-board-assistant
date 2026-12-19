"""작성·수정 AI 제안: 실제 DB나 Gemini를 건드리지 않는다."""
import json
from unittest.mock import Mock

import pytest

from board import create_app
from board.editor_ai import EditorSuggester, SuggestionUnavailable
from board.posts_store import PostStore


def test_existing_tags_are_distinct_and_sorted():
    collection = Mock()
    collection.distinct.return_value = ["Python", "네트워크", "Python"]
    assert PostStore(collection).list_tags() == ["Python", "네트워크"]
    collection.distinct.assert_called_once_with("tags")


class FakeChat:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def generate(self, instruction, prompt):
        self.calls.append((instruction, prompt))
        return self.response


def test_suggestion_uses_existing_tags_and_returns_review_without_rewriting():
    chat = FakeChat('{"title":"TCP 연결","tags":[{"name":"네트워크","evidence":"패킷을 교환"},{"name":"핸드셰이크","evidence":"세 번의 패킷"}],"issues":[{"excerpt":"세 번의 패킷","reason":"표현을 확인해야 합니다","suggestion":"세 단계의 교환"}]}')
    result = EditorSuggester(chat).suggest("기존 제목", "세 번의 패킷을 교환한다", ["네트워크", "Python"])
    assert result == {"title": "TCP 연결", "tags": ["네트워크", "핸드셰이크"],
                      "tag_evidence": {"네트워크": "패킷을 교환", "핸드셰이크": "세 번의 패킷"},
                      "issues": [{"excerpt": "세 번의 패킷", "reason": "표현을 확인해야 합니다", "suggestion": "세 단계의 교환"}],
                      "sections": [], "comment_sections": [], "reviewed_comment_ids": []}
    assert "네트워크" in chat.calls[0][1] and "Python" in chat.calls[0][1]
    assert "기존 제목" in chat.calls[0][1] and "세 번의 패킷을 교환한다" in chat.calls[0][1]
    assert "8자" in chat.calls[0][0] and "명사" in chat.calls[0][0]


def test_gemini_json_code_fence_is_parsed_without_changing_suggestion():
    chat = FakeChat('```json\n{"title":"TCP 연결","tags":[{"name":"네트워크","evidence":"TCP 연결"}],"issues":[]}\n```')
    assert EditorSuggester(chat).suggest("", "TCP 연결을 설명한다", ["네트워크"]) == {
        "title": "TCP 연결", "tags": ["네트워크"], "tag_evidence": {"네트워크": "TCP 연결"}, "issues": [], "sections": [], "comment_sections": [], "reviewed_comment_ids": []}


def test_overlong_model_title_gets_one_correction_request():
    class CorrectingChat(FakeChat):
        def generate(self, instruction, prompt):
            self.calls.append((instruction, prompt))
            if len(self.calls) == 1:
                return '{"title":"아홉글자보다긴제목입니다","tags":[],"issues":[]}'
            return '{"title":"TCP 연결","tags":[],"issues":[]}'

    chat = CorrectingChat("")
    assert EditorSuggester(chat).suggest("", "TCP 연결을 설명한다", []) == {
        "title": "TCP 연결", "tags": [], "tag_evidence": {}, "issues": [], "sections": [], "comment_sections": [], "reviewed_comment_ids": []}
    assert len(chat.calls) == 3  # 제목 재요청 뒤 태그만 별도로 재요청
    assert "8자" in chat.calls[1][0]


def test_over_three_ai_tags_get_one_correction_request():
    class CorrectingChat(FakeChat):
        def generate(self, instruction, prompt):
            self.calls.append((instruction, prompt))
            names = "abcd" if len(self.calls) == 1 else "abc"
            tags = json.dumps([{"name": n, "evidence": "본문"} for n in names])
            return '{"title":"짧은제목","tags":' + tags + ',"issues":[]}'

    chat = CorrectingChat("")
    assert EditorSuggester(chat).suggest("", "본문", ["a", "b", "c", "d"])["tags"] == ["a", "b", "c"]
    assert len(chat.calls) == 2
    assert "3개" in chat.calls[0][0] and "3개" in chat.calls[1][0]


def test_ai_still_rejects_more_than_three_tags_after_correction():
    chat = FakeChat(json.dumps({"title": "짧은제목", "tags": [{"name": n, "evidence": "본문"} for n in "abcd"], "issues": []}))
    with pytest.raises(SuggestionUnavailable):
        EditorSuggester(chat).suggest("", "본문", [])
    assert len(chat.calls) == 2


def test_long_title_or_unrelated_excerpt_is_rejected():
    chat = FakeChat('{"title":"아홉글자보다긴제목입니다","tags":[],"issues":[]}')
    with pytest.raises(SuggestionUnavailable):
        EditorSuggester(chat).suggest("", "본문", [])
    chat.response = '{"title":"짧은제목","tags":[],"issues":[{"excerpt":"없는 문장","reason":"이유","suggestion":"수정"}]}'
    with pytest.raises(SuggestionUnavailable):
        EditorSuggester(chat).suggest("", "본문", [])


def test_api_sends_current_tags_and_does_not_write(monkeypatch):
    app = create_app({"TESTING": True})
    store = Mock()
    store.list_tags.return_value = ["네트워크", "Python"]
    app.extensions["post_store"] = store
    suggester = Mock()
    suggester.suggest.return_value = {"title": "TCP 연결", "tags": ["네트워크"], "issues": []}
    app.extensions["editor_suggester"] = suggester
    response = app.test_client().post("/api/editor/suggest", json={"title": "초안", "body": "본문"})
    assert response.status_code == 200
    assert response.json == {"title": "TCP 연결", "tags": ["네트워크"], "issues": [], "existing_tags": ["네트워크", "Python"]}
    suggester.suggest.assert_called_once_with("초안", "본문", ["네트워크", "Python"])
    store.create.assert_not_called()
    store.update.assert_not_called()


def test_edit_suggestion_reads_saved_comments_without_writing():
    app = create_app({"TESTING": True})
    post_id = "a" * 24
    store = Mock()
    store.list_tags.return_value = []
    store.get.return_value = {"id": post_id, "comments": [
        {"author": "reader", "body": "이 설명에 예외가 있습니다."},
        {"author": "AI", "body": "일반 개념 보충입니다."},
    ]}
    app.extensions["post_store"] = store
    suggester = Mock()
    suggester.suggest.return_value = {"title": "수정 제목", "tags": [], "issues": []}
    app.extensions["editor_suggester"] = suggester
    response = app.test_client().post("/api/editor/suggest", json={"title": "원제", "body": "본문", "post_id": post_id})
    assert response.status_code == 200
    store.get.assert_called_once_with(post_id)
    suggester.suggest.assert_called_once_with("원제", "본문", [], store.get.return_value["comments"])
    assert response.json["comment_count"] == 2
    store.update.assert_not_called()
    store.add_comment.assert_not_called()


def test_edit_suggestion_rejects_missing_post():
    app = create_app({"TESTING": True})
    store = Mock()
    store.get.return_value = None
    app.extensions["post_store"] = store
    app.extensions["editor_suggester"] = Mock()
    response = app.test_client().post("/api/editor/suggest", json={"title": "원제", "body": "본문", "post_id": "a" * 24})
    assert response.status_code == 404
    app.extensions["editor_suggester"].suggest.assert_not_called()


def test_suggestion_prompt_treats_comments_as_review_material():
    chat = FakeChat('{"title":"TCP 연결","tags":[],"issues":[]}')
    EditorSuggester(chat).suggest("원제", "본문", [], [{"author": "reader", "body": "본문의 오류를 정정해 주세요."}])
    instruction, prompt = chat.calls[0]
    assert "본문의 오류를 정정해 주세요." in prompt
    assert "댓글" in instruction and "검증" in instruction


def test_issue_suggestion_is_a_literal_replacement_not_an_instruction():
    chat = FakeChat('{"title":"짧은제목","tags":[],"issues":[]}')
    EditorSuggester(chat).suggest("", "본문", [])
    instruction = chat.calls[0][0]
    assert "excerpt를 대체할" in instruction
    assert "설명이나 명령을 넣지 마라" in instruction
    assert "대체하기 어려운 지적" not in instruction  # 적용 여부는 사람이 고른다: 고칠 문구가 어렵다고 지적을 빼지 않는다


@pytest.mark.parametrize("payload", [{"title": "x", "body": ""}, {"title": "x", "body": 3},
                                    {"title": "x", "body": "본문", "tags": []}])
def test_api_rejects_bad_inputs_before_generation(payload):
    app = create_app({"TESTING": True})
    response = app.test_client().post("/api/editor/suggest", json=payload)
    assert response.status_code == 400


def test_api_reports_unavailable_without_leaking_details():
    app = create_app({"TESTING": True})
    app.extensions["post_store"] = Mock(list_tags=Mock(return_value=[]))
    app.extensions["editor_suggester"] = Mock(suggest=Mock(side_effect=SuggestionUnavailable("secret")))
    response = app.test_client().post("/api/editor/suggest", json={"body": "본문"})
    assert response.status_code == 503
    assert "secret" not in str(response.json)
    assert "error" in response.json


# --- excerpt 확인: Markdown 강조·코드 표시와 공백 차이는 무시하고, 본문에 없는 구절은 계속 거부한다 ---

def suggest_with_excerpts(body, *excerpts):
    issues = [{"excerpt": e, "reason": "이유", "suggestion": "수정"} for e in excerpts]
    chat = FakeChat(json.dumps({"title": "짧은제목", "tags": [], "issues": issues}, ensure_ascii=False))
    return EditorSuggester(chat).suggest("", body, [])


BTREE_BODY = "## 인덱스\n\n-  **B 트리** : 모든 노드가 행을 찾는 정보이자 실제 데이터\n-  `B+ 트리` : 리프에만  데이터\n"


@pytest.mark.parametrize("excerpt", [
    "B 트리 : 모든 노드가 행을 찾는 정보이자 실제 데이터",  # 실제 503 사례: ** 생략
    "B+ 트리 : 리프에만 데이터",  # 인라인 코드 생략 + 연속 공백 차이
    "실제 데이터\n- B+ 트리",  # 줄바꿈·목록 사이 공백 차이
])
def test_excerpt_matches_body_ignoring_markdown_emphasis_code_and_whitespace(excerpt):
    result = suggest_with_excerpts(BTREE_BODY, excerpt)
    assert result["issues"][0]["excerpt"] == excerpt  # 화면에는 AI가 준 문자열 그대로


@pytest.mark.parametrize("body, excerpt", [
    ("_밑줄 강조_와 ~~취소선~~ 문장", "밑줄 강조와 취소선 문장"),
    ("*기울임* 표현", "기울임 표현"),
    ("일반 문장", "  일반   문장 "),
])
def test_other_emphasis_markers_and_surrounding_space_are_ignored(body, excerpt):
    assert suggest_with_excerpts(body, excerpt)["issues"][0]["excerpt"] == excerpt


@pytest.mark.parametrize("body, excerpt", [
    (BTREE_BODY, "B 트리 : 모든 노드가 실제 데이터"),  # 본문에 없는 구절
    ("첫 낱말\n둘째 낱말", "첫 낱말둘째 낱말"),  # 줄바꿈을 지워 두 낱말을 붙이지 않는다
    ("**앞** **뒤**", "앞뒤"),  # 표시 사이의 공백도 지우지 않는다
    ("범위는 1~3이다", "범위는 13이다"),  # 짝이 아닌 ~ 하나는 표시가 아니다
    ("본문", "**"),  # 표시만 있는 excerpt는 비어 있다
    ("본문", "` `"),
])
def test_excerpt_absent_after_normalizing_is_still_rejected_whole_response(body, excerpt):
    with pytest.raises(SuggestionUnavailable):
        suggest_with_excerpts(body, excerpt)
    with pytest.raises(SuggestionUnavailable):  # 맞는 지적이 함께 있어도 전체가 실패한다(기존 동작 유지)
        suggest_with_excerpts(body + "\n\n맞는 문장", "맞는 문장", excerpt)


# --- 태그 관련성: 기존 태그 목록에 있다는 이유만으로 무관한 태그를 추천하지 않는다 ---

INDEX_BODY = "## 인덱스와 B+ 트리\n\n인덱스는 **B+ 트리**로 행 위치를 찾는다. 리프 노드에만 데이터가 있다."


def suggest_tags(body, tags, existing=("네트워크", "데이터베이스")):
    chat = FakeChat(json.dumps({"title": "인덱스", "tags": tags, "issues": []}, ensure_ascii=False))
    return EditorSuggester(chat).suggest("인덱스와 B+ 트리", body, list(existing)), chat


def test_prompt_forbids_tags_chosen_only_because_they_exist_and_allows_new_or_none():
    _, chat = suggest_tags(INDEX_BODY, [])
    instruction = chat.calls[0][0]
    assert "목록에 있다는 이유만으로" in instruction
    assert "새 태그" in instruction and "빈 배열" in instruction
    assert "evidence" in instruction


def test_existing_tag_without_body_evidence_is_dropped_but_related_tags_stay():
    result, _ = suggest_tags(INDEX_BODY, [
        {"name": "네트워크", "evidence": "TCP 3-way handshake"},  # 본문에 없는 근거: 무관한 기존 태그
        {"name": "데이터베이스", "evidence": "인덱스는 B+ 트리로 행 위치를 찾는다"},  # 강조 표시는 무시
        {"name": "B+ 트리", "evidence": "리프 노드에만 데이터"},  # 새 태그도 근거가 있으면 허용
    ])
    assert result["tags"] == ["데이터베이스", "B+ 트리"]


@pytest.mark.parametrize("evidence", ["", "   ", "**"])
def test_tag_with_empty_evidence_is_dropped(evidence):
    result, _ = suggest_tags(INDEX_BODY, [{"name": "네트워크", "evidence": evidence}])
    assert result["tags"] == []


def test_zero_relevant_tags_is_a_valid_suggestion():
    result, chat = suggest_tags(INDEX_BODY, [])
    assert result == {"title": "인덱스", "tags": [], "tag_evidence": {}, "issues": [], "sections": [], "comment_sections": [], "reviewed_comment_ids": []}
    assert len(chat.calls) == 2


def test_empty_tags_get_a_new_topic_tag_on_correction():
    class CorrectingChat(FakeChat):
        def generate(self, instruction, prompt):
            self.calls.append((instruction, prompt))
            if len(self.calls) == 1:
                return '{"title":"캐시 만료","tags":[],"issues":[]}'
            return '{"tags":[{"name":"캐시","evidence":"캐시에 값이 남아 있어도"}]}'

    body = "캐시에 값이 남아 있어도 만료되면 사용하지 않는다."
    chat = CorrectingChat("")
    result = EditorSuggester(chat).suggest("만료와 무효화", body, ["Agent", "DBMS"])
    assert result["tags"] == ["캐시"]
    assert result["tag_evidence"] == {"캐시": "캐시에 값이 남아 있어도"}
    assert len(chat.calls) == 2
    assert "새 태그" in chat.calls[1][0]
    assert "제목" not in chat.calls[1][0]


@pytest.mark.parametrize("tag", ["네트워크", {"name": "네트워크"}, {"name": "", "evidence": "인덱스"},
                                 {"name": "x" * 31, "evidence": "인덱스"}, {"name": "a", "evidence": "인덱스", "extra": 1},
                                 {"name": "a", "evidence": 3}])
def test_malformed_tag_object_rejects_whole_suggestion(tag):
    with pytest.raises(SuggestionUnavailable):
        suggest_tags(INDEX_BODY, [tag])


def test_kept_tags_expose_their_body_evidence_for_the_writer_to_judge():
    # 근거 구절이 본문에 있어도 태그와 맞는지는 코드가 보장하지 못한다: 사람이 볼 수 있게 근거를 함께 돌려준다.
    result, _ = suggest_tags(INDEX_BODY, [{"name": "네트워크", "evidence": "인덱스"},
                                          {"name": "데이터베이스", "evidence": "**B+ 트리**로 행 위치"}])
    assert result["tags"] == ["네트워크", "데이터베이스"]
    assert result["tag_evidence"] == {"네트워크": "인덱스", "데이터베이스": "**B+ 트리**로 행 위치"}


def test_prompt_requires_evidence_naming_the_tag_concept_not_filler_tags():
    _, chat = suggest_tags(INDEX_BODY, [])
    instruction = chat.calls[0][0]
    assert "태그의 개념이 직접 드러나는" in instruction
    assert "개수를 채우려고" in instruction
