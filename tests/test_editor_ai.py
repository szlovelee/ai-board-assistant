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
    chat = FakeChat('{"title":"TCP 연결","tags":["네트워크","핸드셰이크"],"issues":[{"excerpt":"세 번의 패킷","reason":"표현을 확인해야 합니다","suggestion":"세 단계의 교환"}]}')
    result = EditorSuggester(chat).suggest("기존 제목", "세 번의 패킷을 교환한다", ["네트워크", "Python"])
    assert result == {"title": "TCP 연결", "tags": ["네트워크", "핸드셰이크"],
                      "issues": [{"excerpt": "세 번의 패킷", "reason": "표현을 확인해야 합니다", "suggestion": "세 단계의 교환"}]}
    assert "네트워크" in chat.calls[0][1] and "Python" in chat.calls[0][1]
    assert "기존 제목" in chat.calls[0][1] and "세 번의 패킷을 교환한다" in chat.calls[0][1]
    assert "8자" in chat.calls[0][0] and "명사" in chat.calls[0][0]


def test_gemini_json_code_fence_is_parsed_without_changing_suggestion():
    chat = FakeChat('```json\n{"title":"TCP 연결","tags":["네트워크"],"issues":[]}\n```')
    assert EditorSuggester(chat).suggest("", "TCP 연결을 설명한다", ["네트워크"]) == {
        "title": "TCP 연결", "tags": ["네트워크"], "issues": []}


def test_overlong_model_title_gets_one_correction_request():
    class CorrectingChat(FakeChat):
        def generate(self, instruction, prompt):
            self.calls.append((instruction, prompt))
            if len(self.calls) == 1:
                return '{"title":"아홉글자보다긴제목입니다","tags":[],"issues":[]}'
            return '{"title":"TCP 연결","tags":[],"issues":[]}'

    chat = CorrectingChat("")
    assert EditorSuggester(chat).suggest("", "TCP 연결을 설명한다", []) == {
        "title": "TCP 연결", "tags": [], "issues": []}
    assert len(chat.calls) == 2
    assert "8자" in chat.calls[1][0]


def test_over_three_ai_tags_get_one_correction_request():
    class CorrectingChat(FakeChat):
        def generate(self, instruction, prompt):
            self.calls.append((instruction, prompt))
            tags = '["a","b","c","d"]' if len(self.calls) == 1 else '["a","b","c"]'
            return '{"title":"짧은제목","tags":' + tags + ',"issues":[]}'

    chat = CorrectingChat("")
    assert EditorSuggester(chat).suggest("", "본문", ["a", "b", "c", "d"])["tags"] == ["a", "b", "c"]
    assert len(chat.calls) == 2
    assert "3개" in chat.calls[0][0] and "3개" in chat.calls[1][0]


def test_ai_still_rejects_more_than_three_tags_after_correction():
    chat = FakeChat('{"title":"짧은제목","tags":["a","b","c","d"],"issues":[]}')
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
