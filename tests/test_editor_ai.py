"""작성·수정 AI 제안: 실제 DB나 Gemini를 건드리지 않는다."""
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
