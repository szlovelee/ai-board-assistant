import io
import re

import pytest

from board import create_app

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
GIF = b"GIF89a" + b"\x00" * 64
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 64
NAME = re.compile(r"^/uploads/[0-9a-f]{32}\.(png|jpg|gif|webp)$")


@pytest.fixture
def upload_dir(tmp_path):
    return tmp_path / "uploads"


@pytest.fixture
def client(upload_dir):
    app = create_app({"MONGO_URI": "mongodb://127.0.0.1:1", "UPLOAD_DIR": str(upload_dir), "TESTING": True})
    return app.test_client()


def upload(client, data, filename="a.png", content_type="image/png"):
    return client.post("/api/uploads", data={"file": (io.BytesIO(data), filename, content_type)},
                       content_type="multipart/form-data")


def stored(upload_dir):
    return sorted(p.name for p in upload_dir.iterdir()) if upload_dir.exists() else []


@pytest.mark.parametrize("data, ext, mime", [
    (PNG, "png", "image/png"), (JPEG, "jpg", "image/jpeg"), (GIF, "gif", "image/gif"), (WEBP, "webp", "image/webp"),
])
def test_upload_raster_is_saved_and_served_same_origin(client, upload_dir, data, ext, mime):
    res = upload(client, data, filename=f"x.{ext}")
    assert res.status_code == 201
    url = res.get_json()["url"]
    assert NAME.match(url) and url.endswith("." + ext)
    assert stored(upload_dir) == [url.rsplit("/", 1)[1]]

    got = client.get(url)
    assert got.status_code == 200 and got.data == data
    assert got.mimetype == mime
    assert got.headers["X-Content-Type-Options"] == "nosniff"


def test_type_is_decided_by_content_not_name_or_header(client, upload_dir):
    res = upload(client, PNG, filename="photo.gif", content_type="image/gif")
    assert res.get_json()["url"].endswith(".png")


@pytest.mark.parametrize("data, filename, content_type", [
    (b"<svg xmlns='http://www.w3.org/2000/svg' onload='alert(1)'/>", "x.svg", "image/svg+xml"),
    (b"<html><script>alert(1)</script></html>", "x.png", "image/png"),
    (b"GIF87", "x.gif", "image/gif"),
    (b"RIFF\x24\x00\x00\x00WAVEfmt ", "x.webp", "image/webp"),
])
def test_non_raster_content_is_rejected_and_not_stored(client, upload_dir, data, filename, content_type):
    res = upload(client, data, filename, content_type)
    assert res.status_code == 415
    assert res.get_json()["error"]["message"]
    assert stored(upload_dir) == []


def test_missing_or_empty_file_is_400(client, upload_dir):
    assert client.post("/api/uploads", data={}, content_type="multipart/form-data").status_code == 400
    assert upload(client, b"").status_code == 400
    assert client.post("/api/uploads", json={"file": "x"}).status_code == 400
    assert stored(upload_dir) == []


@pytest.mark.parametrize("extra", [5 * 1024 * 1024 - 8, 6 * 1024 * 1024])  # 파일 검사에서 거절 / 요청 크기 제한에서 거절
def test_too_large_file_is_413_json_and_not_stored(client, upload_dir, extra):
    res = upload(client, PNG + b"\x00" * extra)
    assert res.status_code == 413
    assert "5MB" in res.get_json()["error"]["message"]
    assert stored(upload_dir) == []


def test_file_at_limit_is_accepted(client, upload_dir):
    data = PNG + b"\x00" * (5 * 1024 * 1024 - len(PNG))
    assert upload(client, data).status_code == 201


def test_json_requests_keep_small_body_limit(client):
    res = client.post("/api/posts", data=b"x" * (2 * 1024 * 1024), content_type="application/json")
    assert res.status_code == 413


def test_path_like_filename_cannot_escape_or_collide(client, upload_dir):
    urls = {upload(client, PNG, filename=name).get_json()["url"]
            for name in ("../../evil.png", "..\\x.png", "/etc/passwd.png", "same.png", "same.png")}
    assert len(urls) == 5
    assert len(stored(upload_dir)) == 5
    assert all(p.parent == upload_dir for p in upload_dir.iterdir())


@pytest.mark.parametrize("path", [
    "/uploads/../board/posts_api.py", "/uploads/%2e%2e/x.png", "/uploads/abc.png",
    "/uploads/" + "0" * 32 + ".svg", "/uploads/" + "0" * 32 + ".png",
])
def test_serving_only_known_upload_names(client, path):
    assert client.get(path).status_code == 404


def test_existing_files_are_kept_across_app_instances(upload_dir):
    first = create_app({"MONGO_URI": "mongodb://127.0.0.1:1", "UPLOAD_DIR": str(upload_dir), "TESTING": True})
    url = upload(first.test_client(), PNG).get_json()["url"]
    second = create_app({"MONGO_URI": "mongodb://127.0.0.1:1", "UPLOAD_DIR": str(upload_dir), "TESTING": True})
    assert second.test_client().get(url).data == PNG


def test_name_collision_keeps_existing_file_and_saves_under_new_name(client, upload_dir, monkeypatch):
    import uuid
    first = upload(client, PNG).get_json()["url"]
    taken = uuid.UUID(first.split("/")[-1].split(".")[0])
    fresh = uuid.UUID("f" * 32)
    seq = iter([taken, fresh])
    import board.image_store
    monkeypatch.setattr(board.image_store.uuid, "uuid4", lambda: next(seq))
    res = upload(client, PNG + b"second")  # 같은 확장자여야 같은 이름으로 충돌한다
    assert res.status_code == 201
    assert res.get_json()["url"] == f"/uploads/{'f' * 32}.png"
    assert client.get(first).data == PNG  # 기존 파일 보존
    assert len(stored(upload_dir)) == 2
