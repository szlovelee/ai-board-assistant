import os

from flask import Flask, jsonify
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from .image_store import ImageStore
from .posts_api import bp as posts_bp
from .posts_store import PostStore
from .uploads_api import bp as uploads_bp


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        MONGO_URI=os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017"),
        MONGO_DB_NAME=os.environ.get("MONGO_DB_NAME", "ai_board"),
        MAX_CONTENT_LENGTH=1024 * 1024,
        # 기본값: 저장소 밖으로 내보내지 않는 Flask instance 폴더(.gitignore 대상)
        UPLOAD_DIR=os.environ.get("UPLOAD_DIR") or os.path.join(app.instance_path, "uploads"),
    )
    if config:
        app.config.update(config)

    # tz_aware: created_at을 UTC로 다시 읽어 ISO 8601로 일관되게 내보낸다.
    client = MongoClient(app.config["MONGO_URI"], tz_aware=True, serverSelectionTimeoutMS=2000)
    app.extensions["mongo_client"] = client
    app.extensions["post_store"] = PostStore(client[app.config["MONGO_DB_NAME"]]["posts"])
    app.extensions["image_store"] = ImageStore(app.config["UPLOAD_DIR"])

    app.register_blueprint(posts_bp)
    app.register_blueprint(uploads_bp)

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.after_request
    def security_headers(resp):
        resp.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' https: data:"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp

    @app.errorhandler(HTTPException)
    def http_error(e):
        return jsonify(error={"code": e.name, "message": e.description}), e.code

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(e):
        return jsonify(error={"code": e.name, "message": "요청이 너무 큽니다. 이미지는 5MB, 글·note 요청은 1MB 이하여야 합니다."}), 413

    @app.errorhandler(PyMongoError)
    def db_error(e):
        app.logger.error("MongoDB error: %s", e)
        return jsonify(error={"code": "Service Unavailable", "message": "데이터베이스에 연결할 수 없습니다."}), 503

    @app.errorhandler(Exception)
    def unexpected_error(e):
        app.logger.exception("Unhandled error")
        return jsonify(error={"code": "Internal Server Error", "message": "서버 오류가 발생했습니다."}), 500

    return app
