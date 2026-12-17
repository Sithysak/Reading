import os
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from dotenv import load_dotenv

load_dotenv()

db = SQLAlchemy()


def _resolve_database_url():
    """Use DATABASE_URL (Supabase/Neon Postgres) in cloud, or local SQLite."""
    db_url = os.environ.get("DATABASE_URL", "").strip()
    if db_url:
        # Use pure-Python pg8000 driver for PostgreSQL (works on Mac M1, Windows, and Vercel)
        if db_url.startswith("postgres://"):
            db_url = db_url.replace("postgres://", "postgresql+pg8000://", 1)
        elif db_url.startswith("postgresql://"):
            db_url = db_url.replace("postgresql://", "postgresql+pg8000://", 1)
        return db_url

    # On Vercel without DATABASE_URL, /tmp is the only writable directory
    if os.environ.get("VERCEL"):
        return "sqlite:////tmp/reading.db"

    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    instance_dir = os.path.join(base_dir, "instance")
    os.makedirs(instance_dir, exist_ok=True)
    return "sqlite:///" + os.path.join(instance_dir, "reading.db")


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-reading-tracker-secret")
    app.config["SQLALCHEMY_DATABASE_URI"] = _resolve_database_url()
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    db.init_app(app)

    from app import models  # noqa: F401
    from app.routes import bp

    app.register_blueprint(bp)

    with app.app_context():
        db.create_all()
        models.ensure_defaults()

    return app
