"""이미지 업로드 HTTP API: multipart 요청을 받아 ImageStore에 맡기고 결과를 JSON·파일 응답으로 돌려준다."""
from flask import Blueprint, abort, current_app, jsonify, request, send_from_directory

from .image_store import MAX_IMAGE_BYTES, EmptyImage, ImageTooLarge, UnsupportedImage

bp = Blueprint("uploads", __name__)

_STATUS = {EmptyImage: 400, ImageTooLarge: 413, UnsupportedImage: 415}


def _store():
    return current_app.extensions["image_store"]


@bp.post("/api/uploads")
def upload_image():
    # 이 경로만 이미지 크기만큼 본문을 허용한다. 다른 API는 앱 전체 1MB 제한을 유지한다.
    request.max_content_length = MAX_IMAGE_BYTES + 64 * 1024
    file = request.files.get("file")
    if file is None:
        abort(400, description="이미지 파일(file)이 필요합니다.")
    try:
        name = _store().save(file.stream)
    except (EmptyImage, ImageTooLarge, UnsupportedImage) as e:
        abort(_STATUS[type(e)], description=str(e))
    return jsonify(url=f"/uploads/{name}"), 201


@bp.get("/uploads/<name>")
def serve_upload(name):
    if not _store().is_valid_name(name):
        abort(404, description="파일을 찾을 수 없습니다.")
    # 이름이 무작위이고 내용이 바뀌지 않으므로 오래 캐시해도 된다.
    return send_from_directory(_store().folder, name, max_age=31536000)
