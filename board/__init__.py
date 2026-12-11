import os

import click
from flask import Flask, jsonify
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from .image_store import ImageStore
from .editor_ai import EditorSuggester
from .editor_ai_api import bp as editor_ai_bp
from .graph_api import bp as graph_bp
from .posts_api import bp as posts_bp
from .posts_store import PostStore
from .rag_answer import GeminiChat, RagAnswerer
from .rag_api import bp as rag_bp
from .rag_index import GeminiEmbedder, RagSync, open_index
from .uploads_api import bp as uploads_bp


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        MONGO_URI=os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017"),
        MONGO_DB_NAME=os.environ.get("MONGO_DB_NAME", "ai_board"),
        MAX_CONTENT_LENGTH=1024 * 1024,
        # 기본값: 저장소 밖으로 내보내지 않는 Flask instance 폴더(.gitignore 대상)
        UPLOAD_DIR=os.environ.get("UPLOAD_DIR") or os.path.join(app.instance_path, "uploads"),
        RAG_CHROMA_DIR=os.environ.get("RAG_CHROMA_DIR") or os.path.join(app.instance_path, "chroma"),
        RAG_EMBEDDING_MODEL=os.environ.get("RAG_EMBEDDING_MODEL", "gemini-embedding-2"),
        # 차원을 바꾸면 기존 Chroma 색인과 맞지 않으므로 폴더를 비우고 다시 색인한다.
        RAG_EMBEDDING_DIMENSIONS=int(os.environ.get("RAG_EMBEDDING_DIMENSIONS", "768")),
        RAG_CHAT_MODEL=os.environ.get("RAG_CHAT_MODEL", "gemini-3.5-flash-lite"),  # 답변 생성(2차)에서 사용
        # 근거 부족 기준(임시값, M01 근거): 질문과의 유사도가 이보다 낮은 조각은 조각마다 버린다.
        RAG_MIN_SCORE=float(os.environ.get("RAG_MIN_SCORE", "0.64")),
        RAG_EMBED=None,  # 테스트가 가짜 embedder(documents·query)를 넣는 자리
        RAG_CHAT=None,  # 테스트가 가짜 LLM(generate)을 넣는 자리
    )
    if config:
        app.config.update(config)

    # tz_aware: created_at을 UTC로 다시 읽어 ISO 8601로 일관되게 내보낸다.
    client = MongoClient(app.config["MONGO_URI"], tz_aware=True, serverSelectionTimeoutMS=2000)
    app.extensions["mongo_client"] = client
    app.extensions["post_store"] = PostStore(client[app.config["MONGO_DB_NAME"]]["posts"])
    app.extensions["image_store"] = ImageStore(app.config["UPLOAD_DIR"])

    # RAG 색인: 테스트가 embedder를 넣었거나, 테스트가 아니고 GEMINI_API_KEY가 있을 때만 켠다.
    embed, chat = app.config["RAG_EMBED"], app.config["RAG_CHAT"]
    if embed is None and not app.testing and os.environ.get("GEMINI_API_KEY"):
        key = os.environ["GEMINI_API_KEY"]
        embed = GeminiEmbedder(app.config["RAG_EMBEDDING_MODEL"], app.config["RAG_EMBEDDING_DIMENSIONS"], key)
        chat = GeminiChat(app.config["RAG_CHAT_MODEL"], key)
    if embed is not None:
        rag_index = open_index(app.config["RAG_CHROMA_DIR"], embed)
        app.extensions["rag_sync"] = RagSync(app.extensions["post_store"], rag_index)
        if chat is not None:
            app.extensions["rag_answerer"] = RagAnswerer(rag_index, chat, app.config["RAG_MIN_SCORE"])
    if chat is not None:
        app.extensions["editor_suggester"] = EditorSuggester(chat)

    @app.cli.command("rag-reindex")
    def rag_reindex():
        """MongoDB 글과 Chroma 색인을 지문으로 맞춘다(처음 전체 색인 포함)."""
        rag = app.extensions.get("rag_sync")
        if rag is None:
            raise click.ClickException("RAG가 꺼져 있다: GEMINI_API_KEY를 설정하라.")
        click.echo(rag.index.reindex(app.extensions["post_store"].list_for_index()))

    @app.cli.command("note-ids")
    def note_ids():
        """ID 없는 기존 note에 ID를 붙인다(내용·작성자·작성 시각 유지, 다시 실행해도 같은 결과)."""
        posts, notes, skipped = app.extensions["post_store"].add_missing_comment_ids()
        click.echo(f"note ID 추가: 글 {posts}개, note {notes}개")
        if skipped:
            raise click.ClickException(f"실행 중 note가 바뀐 글 {skipped}개를 건너뛰었다. 명령을 다시 실행하라.")

    app.register_blueprint(posts_bp)
    app.register_blueprint(uploads_bp)
    app.register_blueprint(rag_bp)
    app.register_blueprint(editor_ai_bp)
    app.register_blueprint(graph_bp)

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
