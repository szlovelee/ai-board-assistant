import os
import re
import uuid
from datetime import datetime, timezone

import pytest
from bson import ObjectId

from board import create_app
from board.posts_validation import ValidationError, validate_post, validate_post_update
from board.rendering import render_markdown

TEST_MONGO_URI = os.environ.get("TEST_MONGO_URI")
needs_mongo = pytest.mark.skipif(not TEST_MONGO_URI, reason="TEST_MONGO_URI 미설정: 실제 MongoDB 테스트 생략")
ISO_UTC = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$")


@pytest.fixture
def client():
    db_name = f"ai_board_test_{uuid.uuid4().hex[:8]}"
    app = create_app({"MONGO_URI": TEST_MONGO_URI, "MONGO_DB_NAME": db_name, "TESTING": True})
    yield app.test_client()
    mongo = app.extensions["mongo_client"]
    mongo.drop_database(db_name)
    mongo.close()


def new_post(client, **overrides):
    payload = {"title": "RAG 질문", "body": "# 제목\n\n본문", "author": "student01", "tags": ["RAG"]}
    payload.update(overrides)
    return client.post("/api/posts", json=payload)


# --- MongoDB 없이 실행되는 테스트 ---
def test_create_and_update_limit_tags_to_three():
    payload = {"title": "제목", "body": "본문", "tags": ["a", "b", "c"]}
    assert validate_post(payload)["tags"] == ["a", "b", "c"]
    assert validate_post_update(payload)["tags"] == ["a", "b", "c"]
    payload["tags"].append("d")
    for validate in (validate_post, validate_post_update):
        with pytest.raises(ValidationError, match="3개 이하"):
            validate(payload)


def test_markdown_escapes_raw_html_and_blocks_js_links():
    html = render_markdown('<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>\n\n[x](javascript:alert(1))')
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "<img" not in html
    assert 'href="javascript:' not in html


def test_markdown_renders_basic_syntax():
    html = render_markdown("# 제목\n\n**굵게** [링크](https://example.com)")
    assert "<h1>제목</h1>" in html and "<strong>굵게</strong>" in html
    assert '<a href="https://example.com">' in html


def test_invalid_id_is_404_without_db_lookup():
    app = create_app({"MONGO_URI": "mongodb://127.0.0.1:1", "TESTING": True})
    res = app.test_client().get("/api/posts/not-an-object-id")
    assert res.status_code == 404
    assert res.get_json()["error"]["message"] == "Notebook을 찾을 수 없습니다."


def test_unreachable_db_returns_503_json():
    app = create_app({"MONGO_URI": "mongodb://127.0.0.1:1/?serverSelectionTimeoutMS=200", "TESTING": True})
    res = app.test_client().get("/api/posts")
    assert res.status_code == 503
    assert "error" in res.get_json()


def test_index_page_and_security_headers():
    app = create_app({"MONGO_URI": "mongodb://127.0.0.1:1", "TESTING": True})
    res = app.test_client().get("/")
    assert res.status_code == 200 and b'id="app"' in res.data
    assert "default-src 'self'" in res.headers["Content-Security-Policy"]


# --- 실제 MongoDB가 필요한 테스트 ---

@needs_mongo
def test_create_then_list_and_detail(client):
    res = new_post(client, tags=[" RAG ", "RAG", "embedding"])
    assert res.status_code == 201
    created = res.get_json()
    assert created["tags"] == ["RAG", "embedding"]
    assert ISO_UTC.match(created["created_at"])

    listed = client.get("/api/posts").get_json()["posts"]
    assert [p["id"] for p in listed] == [created["id"]]
    assert "body" not in listed[0] and listed[0]["comment_count"] == 0

    detail = client.get(f"/api/posts/{created['id']}").get_json()
    assert detail["body"] == "# 제목\n\n본문"  # Markdown 원문 보존
    assert "<h1>제목</h1>" in detail["body_html"]
    assert detail["created_at"] == created["created_at"]
    assert detail["comments"] == []


@needs_mongo
def test_list_page_flags_returns_current_distinct_names(client):
    new_post(client, tags=["Redis", "TTL"])
    new_post(client, tags=["TTL", "Cache"])
    response = client.get("/api/posts/tags")
    assert response.status_code == 200
    assert response.get_json() == {"page_flags": ["Cache", "Redis", "TTL"]}


@needs_mongo
def test_list_is_newest_first(client):
    first = new_post(client, title="첫 글").get_json()
    second = new_post(client, title="둘째 글").get_json()
    ids = [p["id"] for p in client.get("/api/posts").get_json()["posts"]]
    assert ids == [second["id"], first["id"]]


@needs_mongo
def test_xss_body_is_stored_raw_but_rendered_escaped(client):
    body = "<script>alert(1)</script>"
    post = new_post(client, body=body).get_json()
    detail = client.get(f"/api/posts/{post['id']}").get_json()
    assert detail["body"] == body
    assert "<script>" not in detail["body_html"]


@needs_mongo
@pytest.mark.parametrize("payload", [
    {"title": "", "body": "b", "author": "a"},
    {"title": "   ", "body": "b", "author": "a"},
    {"title": "t", "body": "b", "author": 123},
    {"title": "t", "body": "b", "author": "a", "tags": "RAG"},
    {"title": "t", "body": "b", "author": "a", "tags": [1]},
    {"title": "t", "body": "b", "author": "a", "tags": ["x"] * 11},
    {"title": "t" * 201, "body": "b", "author": "a"},
    {"title": "t", "body": "b", "author": "a", "created_at": "2020-01-01"},
    ["not", "object"],
])
def test_create_rejects_invalid_input_without_storing(client, payload):
    res = client.post("/api/posts", json=payload)
    assert res.status_code == 400
    assert res.get_json()["error"]["message"]
    assert client.get("/api/posts").get_json()["posts"] == []


@needs_mongo
def test_create_rejects_non_json_body(client):
    res = client.post("/api/posts", data="title=x", content_type="application/x-www-form-urlencoded")
    assert res.status_code == 400


@needs_mongo
def test_add_comment_and_read_back(client):
    post = new_post(client).get_json()
    res = client.post(f"/api/posts/{post['id']}/comments", json={"author": "student02", "body": "<b>좋아요</b>"})
    assert res.status_code == 201
    comment = res.get_json()
    assert comment["body"] == "<b>좋아요</b>" and ISO_UTC.match(comment["created_at"])

    detail = client.get(f"/api/posts/{post['id']}").get_json()
    assert detail["comments"] == [comment]
    assert client.get("/api/posts").get_json()["posts"][0]["comment_count"] == 1


@needs_mongo
def test_comment_validation_and_missing_post(client):
    post = new_post(client).get_json()
    assert client.post(f"/api/posts/{post['id']}/comments", json={"author": "a", "body": " "}).status_code == 400
    assert client.post(f"/api/posts/{post['id']}/comments", json={"author": "a", "body": "x" * 5001}).status_code == 400
    assert client.get(f"/api/posts/{post['id']}").get_json()["comments"] == []

    missing = "0" * 24
    assert client.get(f"/api/posts/{missing}").status_code == 404
    assert client.post(f"/api/posts/{missing}/comments", json={"author": "a", "body": "b"}).status_code == 404


# --- 수정·삭제 ---

@needs_mongo
def test_update_replaces_fields_and_keeps_id_comments_created_at(client):
    post = new_post(client).get_json()
    comment = client.post(f"/api/posts/{post['id']}/comments", json={"author": "c", "body": "댓글"}).get_json()
    assert post["updated_at"] is None

    res = client.put(f"/api/posts/{post['id']}", json={"title": " 새 제목 ", "body": "# 새 본문", "author": "b", "tags": ["x", "x", " y "]})
    assert res.status_code == 200
    updated = res.get_json()
    assert updated["id"] == post["id"] and updated["created_at"] == post["created_at"]
    assert (updated["title"], updated["body"], updated["author"], updated["tags"]) == ("새 제목", "# 새 본문", "b", ["x", "y"])
    assert "<h1>새 본문</h1>" in updated["body_html"]
    assert updated["comments"] == [comment]
    assert ISO_UTC.match(updated["updated_at"]) and updated["updated_at"] >= updated["created_at"]

    again = client.get(f"/api/posts/{post['id']}").get_json()  # 새 요청으로 저장 상태 확인
    assert again == updated
    listed = client.get("/api/posts").get_json()["posts"]
    assert [(p["id"], p["title"], p["comment_count"]) for p in listed] == [(post["id"], "새 제목", 1)]


@needs_mongo
def test_update_without_tags_clears_tags(client):
    post = new_post(client, tags=["a"]).get_json()
    res = client.put(f"/api/posts/{post['id']}", json={"title": "t", "body": "b", "author": "a"})
    assert res.get_json()["tags"] == []


@needs_mongo
@pytest.mark.parametrize("payload", [
    {"title": "", "body": "b", "author": "a"},
    {"title": "t", "body": "b", "author": 123},
    {"title": "t", "body": "b", "author": "a", "tags": "x"},
    {"title": "t", "body": "b", "author": "a", "comments": []},
    {"title": "t", "body": "b", "author": "a", "created_at": "2020-01-01"},
    {"title": "t", "body": "b", "author": "a", "id": "x"},
    ["not", "object"],
])
def test_update_rejects_invalid_input_without_changing_post(client, payload):
    post = new_post(client).get_json()
    res = client.put(f"/api/posts/{post['id']}", json=payload)
    assert res.status_code == 400 and res.get_json()["error"]["message"]
    assert client.get(f"/api/posts/{post['id']}").get_json() == post


@needs_mongo
def test_update_and_delete_missing_or_invalid_id_is_404(client):
    body = {"title": "t", "body": "b", "author": "a"}
    for pid in ("0" * 24, "not-an-id"):
        assert client.put(f"/api/posts/{pid}", json=body).status_code == 404
        res = client.delete(f"/api/posts/{pid}")
        assert res.status_code == 404 and res.get_json()["error"]["message"]
    assert client.get("/api/posts").get_json()["posts"] == []


@needs_mongo
def test_delete_removes_only_that_post(client):
    keep = new_post(client, title="남길 글").get_json()
    gone = new_post(client, title="지울 글").get_json()
    res = client.delete(f"/api/posts/{gone['id']}")
    assert res.status_code == 204 and res.data == b""
    assert client.get(f"/api/posts/{gone['id']}").status_code == 404
    assert [p["id"] for p in client.get("/api/posts").get_json()["posts"]] == [keep["id"]]
    assert client.delete(f"/api/posts/{gone['id']}").status_code == 404
    assert client.post(f"/api/posts/{gone['id']}/comments", json={"author": "a", "body": "b"}).status_code == 404


# --- 작성자 없는 작성·수정과 note(API는 comments 그대로) ---

@needs_mongo
@pytest.mark.parametrize("author", [None, "", "   "])
def test_create_without_author_records_unknown(client, author):
    payload = {"title": "t", "body": "b"}
    if author is not None:
        payload["author"] = author
    res = client.post("/api/posts", json=payload)
    assert res.status_code == 201 and res.get_json()["author"] == "unknown"
    assert client.get("/api/posts").get_json()["posts"][0]["author"] == "unknown"


@needs_mongo
def test_create_with_explicit_author_still_works_for_old_clients(client):
    assert new_post(client, author=" student01 ").get_json()["author"] == "student01"
    assert client.post("/api/posts", json={"title": "t", "body": "b", "author": 123}).status_code == 400
    assert client.post("/api/posts", json={"title": "t", "body": "b", "author": "a" * 51}).status_code == 400


@needs_mongo
@pytest.mark.parametrize("author", [None, "", "  "])
def test_update_without_author_keeps_original_author(client, author):
    post = new_post(client, author="원래작성자").get_json()
    payload = {"title": "새 제목", "body": "b"}
    if author is not None:
        payload["author"] = author
    res = client.put(f"/api/posts/{post['id']}", json=payload)
    assert res.status_code == 200 and res.get_json()["author"] == "원래작성자"
    assert client.get(f"/api/posts/{post['id']}").get_json()["author"] == "원래작성자"


@needs_mongo
def test_update_with_explicit_author_still_changes_it(client):
    post = new_post(client).get_json()
    res = client.put(f"/api/posts/{post['id']}", json={"title": "t", "body": "b", "author": "new"})
    assert res.get_json()["author"] == "new"


@needs_mongo
def test_note_without_author_records_unknown_and_keeps_comments_contract(client):
    post = new_post(client).get_json()
    res = client.post(f"/api/posts/{post['id']}/comments", json={"body": "기록"})
    assert res.status_code == 201 and res.get_json()["author"] == "unknown"
    detail = client.get(f"/api/posts/{post['id']}").get_json()
    assert detail["comments"][0]["body"] == "기록"
    msg = client.post(f"/api/posts/{post['id']}/comments", json={"body": " "}).get_json()["error"]["message"]
    assert "Sticky Memo" in msg and "댓글" not in msg and "note" not in msg


@needs_mongo
@pytest.mark.parametrize("author", [None, " " * 51, 0, []])
def test_explicit_invalid_author_is_rejected_on_create_update_and_note(client, author):
    # 키를 생략한 경우와 달리, JSON null·한도 초과 공백·잘못된 타입을 명시하면 400이다.
    post = new_post(client, author="원래작성자").get_json()
    assert client.post("/api/posts", json={"title": "t", "body": "b", "author": author}).status_code == 400
    assert client.put(f"/api/posts/{post['id']}", json={"title": "t", "body": "b", "author": author}).status_code == 400
    assert client.post(f"/api/posts/{post['id']}/comments", json={"body": "x", "author": author}).status_code == 400
    assert [p["id"] for p in client.get("/api/posts").get_json()["posts"]] == [post["id"]]
    assert client.get(f"/api/posts/{post['id']}").get_json() == post


# --- note 수정·삭제와 기존 note ID 추가 ---

NOTE_ID = re.compile(r"^[0-9a-f]{24}$")


def add_note(client, post_id, **payload):
    payload.setdefault("body", "기록")
    return client.post(f"/api/posts/{post_id}/comments", json=payload)


def test_note_update_validation_matches_note_create_and_rejects_author():
    from board.posts_validation import validate_comment_update
    assert validate_comment_update({"body": "  고친 기록 "}) == {"body": "고친 기록"}
    assert validate_comment_update({"body": "x" * 5000}) == {"body": "x" * 5000}
    for payload in ({"body": " "}, {"body": "x" * 5001}, {"body": 1}, {}, ["x"],
                    {"body": "b", "author": "AI"}, {"body": "b", "created_at": "2020"}):
        with pytest.raises(ValidationError):
            validate_comment_update(payload)


@needs_mongo
def test_new_note_gets_unique_id_and_no_updated_at(client):
    post = new_post(client).get_json()
    first = add_note(client, post["id"]).get_json()
    second = add_note(client, post["id"]).get_json()
    assert NOTE_ID.match(first["id"]) and NOTE_ID.match(second["id"]) and first["id"] != second["id"]
    assert first["updated_at"] is None
    assert client.get(f"/api/posts/{post['id']}").get_json()["comments"] == [first, second]


@needs_mongo
@pytest.mark.parametrize("author", ["student02", "AI"])
def test_update_note_changes_only_body_and_records_updated_at(client, author):
    post = new_post(client).get_json()
    note = add_note(client, post["id"], author=author, body="처음").get_json()
    other = add_note(client, post["id"], body="다른 note").get_json()

    res = client.put(f"/api/posts/{post['id']}/comments/{note['id']}", json={"body": " 고친 내용 "})
    assert res.status_code == 200
    updated = res.get_json()
    assert {k: updated[k] for k in ("id", "author", "created_at")} == {k: note[k] for k in ("id", "author", "created_at")}
    assert updated["body"] == "고친 내용"
    assert ISO_UTC.match(updated["updated_at"]) and updated["updated_at"] >= note["created_at"]

    detail = client.get(f"/api/posts/{post['id']}").get_json()  # 새 요청으로 저장 상태 확인
    assert detail["comments"] == [updated, other]
    assert detail["updated_at"] is None  # note 수정은 글 수정 시각을 바꾸지 않는다


@needs_mongo
@pytest.mark.parametrize("payload", [{"body": " "}, {"body": "x" * 5001}, {"body": "b", "author": "x"}, {}, ["x"]])
def test_update_note_rejects_invalid_input_without_changing(client, payload):
    post = new_post(client).get_json()
    note = add_note(client, post["id"]).get_json()
    res = client.put(f"/api/posts/{post['id']}/comments/{note['id']}", json=payload)
    assert res.status_code == 400 and res.get_json()["error"]["message"]
    assert client.get(f"/api/posts/{post['id']}").get_json()["comments"] == [note]


@needs_mongo
def test_delete_note_removes_only_that_note(client):
    post = new_post(client).get_json()
    gone = add_note(client, post["id"], body="지울 note").get_json()
    keep = add_note(client, post["id"], body="남길 note").get_json()
    res = client.delete(f"/api/posts/{post['id']}/comments/{gone['id']}")
    assert res.status_code == 204 and res.data == b""
    assert client.get(f"/api/posts/{post['id']}").get_json()["comments"] == [keep]
    assert client.get("/api/posts").get_json()["posts"][0]["comment_count"] == 1
    assert client.delete(f"/api/posts/{post['id']}/comments/{gone['id']}").status_code == 404


@needs_mongo
def test_note_update_and_delete_missing_post_or_note_is_404(client):
    post = new_post(client).get_json()
    note = add_note(client, post["id"]).get_json()
    for pid, nid, message in (("0" * 24, note["id"], "Notebook을 찾을 수 없습니다."), ("not-an-id", note["id"], "Notebook을 찾을 수 없습니다."),
                              (post["id"], "0" * 24, "Sticky Memo를 찾을 수 없습니다."), (post["id"], "nope", "Sticky Memo를 찾을 수 없습니다.")):
        for res in (client.put(f"/api/posts/{pid}/comments/{nid}", json={"body": "b"}),
                    client.delete(f"/api/posts/{pid}/comments/{nid}")):
            assert res.status_code == 404 and res.get_json()["error"]["message"] == message
    assert client.get(f"/api/posts/{post['id']}").get_json()["comments"] == [note]


@needs_mongo
def test_note_ids_command_adds_ids_to_legacy_notes_idempotently(client):
    app = client.application
    posts = app.extensions["mongo_client"][app.config["MONGO_DB_NAME"]]["posts"]
    legacy = [{"author": "a", "body": "옛 note 1", "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc)},
              {"author": "AI", "body": "Q: x\nA : y", "created_at": datetime(2026, 1, 2, tzinfo=timezone.utc)}]
    old_id = posts.insert_one({"title": "옛 글", "body": "b", "author": "u", "tags": [],
                               "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc), "comments": [dict(c) for c in legacy]}).inserted_id
    mixed = new_post(client).get_json()
    new_note = add_note(client, mixed["id"]).get_json()
    posts.update_one({"_id": ObjectId(mixed["id"])}, {"$push": {"comments": dict(legacy[0])}})
    before = client.get(f"/api/posts/{mixed['id']}").get_json()["comments"]
    before_new = before[0]
    assert before[1]["id"] is None  # ID가 없는 기존 note는 null로 내보낸다

    runner = app.test_cli_runner()
    first = runner.invoke(args=["note-ids"])
    assert first.exit_code == 0, first.output
    assert first.output.strip() == "note ID 추가: 글 2개, note 3개"
    doc = posts.find_one({"_id": old_id})
    ids = [c["id"] for c in doc["comments"]]
    assert all(NOTE_ID.match(i) for i in ids) and len(set(ids)) == 2
    assert [{k: v for k, v in c.items() if k != "id"} for c in doc["comments"]] == legacy  # 내용·작성자·시각 그대로
    mixed_after = client.get(f"/api/posts/{mixed['id']}").get_json()["comments"]
    assert mixed_after[0] == before_new == new_note and NOTE_ID.match(mixed_after[1]["id"])

    snapshot = list(posts.find({}, sort=[("_id", 1)]))
    again = runner.invoke(args=["note-ids"])
    assert again.exit_code == 0 and again.output.strip() == "note ID 추가: 글 0개, note 0개"
    assert list(posts.find({}, sort=[("_id", 1)])) == snapshot

    # 추가된 ID로 수정·삭제할 수 있다
    assert client.put(f"/api/posts/{old_id}/comments/{ids[1]}", json={"body": "고침"}).get_json()["author"] == "AI"
    assert client.delete(f"/api/posts/{old_id}/comments/{ids[0]}").status_code == 204


# --- note Markdown: 원문 body와 글 본문과 같은 변환기로 만든 body_html ---

@needs_mongo
def test_note_responses_include_body_html_rendered_like_post_body(client):
    post = new_post(client).get_json()
    src = "**굵게**\n다음 줄<br>강제\n\n- 목록\n\n$x^2$\n\n<script>alert(1)</script>"
    created = add_note(client, post["id"], body=src).get_json()
    assert created["body"] == src and created["body_html"] == render_markdown(src)
    assert "<script>" not in created["body_html"]

    updated = client.put(f"/api/posts/{post['id']}/comments/{created['id']}", json={"body": "Q: 질문\n\nA : 설명"}).get_json()
    assert updated["body"] == "Q: 질문\n\nA : 설명"
    assert updated["body_html"] == "<p>Q: 질문</p>\n<p>A : 설명</p>\n"
    assert client.get(f"/api/posts/{post['id']}").get_json()["comments"] == [updated]
