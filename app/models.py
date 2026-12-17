from datetime import datetime
from app import db


class Book(db.Model):
    __tablename__ = "books"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    author = db.Column(db.String(160), default="Unknown Author")
    total_pages = db.Column(db.Integer, default=200, nullable=False)
    current_page = db.Column(db.Integer, default=0, nullable=False)
    status = db.Column(db.String(20), default="reading", nullable=False)  # to_read, reading, finished
    cover_url = db.Column(db.String(500), default="")
    notes = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    started_at = db.Column(db.DateTime, nullable=True)
    finished_at = db.Column(db.DateTime, nullable=True)

    sessions = db.relationship(
        "ReadingSession",
        backref="book",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="desc(ReadingSession.created_at)",
    )
    annotations = db.relationship(
        "PdfAnnotation",
        backref="book",
        lazy=True,
        cascade="all, delete-orphan",
    )
    clips = db.relationship(
        "PdfClip",
        backref="book",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="desc(PdfClip.created_at)",
    )

    @property
    def progress_percent(self):
        if not self.total_pages or self.total_pages <= 0:
            return 0
        pct = int(round((self.current_page / self.total_pages) * 100))
        return max(0, min(100, pct))

    @property
    def total_minutes(self):
        return sum(s.duration_minutes for s in self.sessions)

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "author": self.author,
            "total_pages": self.total_pages,
            "current_page": self.current_page,
            "status": self.status,
            "cover_url": self.cover_url,
            "notes": self.notes,
            "progress_percent": self.progress_percent,
            "total_minutes": self.total_minutes,
        }


class ReadingSession(db.Model):
    __tablename__ = "reading_sessions"

    id = db.Column(db.Integer, primary_key=True)
    book_id = db.Column(db.Integer, db.ForeignKey("books.id"), nullable=False)
    start_page = db.Column(db.Integer, default=0, nullable=False)
    end_page = db.Column(db.Integer, default=0, nullable=False)
    pages_read = db.Column(db.Integer, default=0, nullable=False)
    duration_minutes = db.Column(db.Integer, default=1, nullable=False)
    note = db.Column(db.String(300), default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class CustomReward(db.Model):
    __tablename__ = "custom_rewards"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.String(300), default="")
    target_type = db.Column(db.String(30), default="xp", nullable=False)  # xp, books, pages, streak
    target_value = db.Column(db.Integer, default=100, nullable=False)
    claimed = db.Column(db.Boolean, default=False, nullable=False)
    claimed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class UserSettings(db.Model):
    __tablename__ = "user_settings"

    id = db.Column(db.Integer, primary_key=True)
    daily_goal_minutes = db.Column(db.Integer, default=20, nullable=False)
    daily_goal_pages = db.Column(db.Integer, default=15, nullable=False)
    reminder_enabled = db.Column(db.Boolean, default=True, nullable=False)
    reminder_time = db.Column(db.String(10), default="21:00", nullable=False)  # HH:MM (24h)
    streak_alert_enabled = db.Column(db.Boolean, default=True, nullable=False)
    timezone_name = db.Column(db.String(64), default="Asia/Bangkok", nullable=False)


class PushSubscription(db.Model):
    __tablename__ = "push_subscriptions"

    id = db.Column(db.Integer, primary_key=True)
    endpoint = db.Column(db.Text, unique=True, nullable=False)
    p256dh = db.Column(db.Text, nullable=False)
    auth = db.Column(db.Text, nullable=False)
    device_label = db.Column(db.String(120), default="Browser Device")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class PdfAnnotation(db.Model):
    """Stores vector drawing/highlighter strokes per book page (normalized 0..1 coords)."""
    __tablename__ = "pdf_annotations"

    id = db.Column(db.Integer, primary_key=True)
    book_id = db.Column(db.Integer, db.ForeignKey("books.id"), nullable=False)
    page_number = db.Column(db.Integer, nullable=False)
    strokes_json = db.Column(db.Text, default="[]", nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint("book_id", "page_number", name="uq_book_page_annotation"),
    )


class PdfClip(db.Model):
    """Stores reading clips / bookmarks where the user reached in a PDF."""
    __tablename__ = "pdf_clips"

    id = db.Column(db.Integer, primary_key=True)
    book_id = db.Column(db.Integer, db.ForeignKey("books.id"), nullable=False)
    page_number = db.Column(db.Integer, nullable=False)
    label = db.Column(db.String(200), default="Reached here", nullable=False)
    note = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "book_id": self.book_id,
            "page_number": self.page_number,
            "label": self.label,
            "note": self.note,
            "created_at": self.created_at.strftime("%b %d, %H:%M"),
        }


def ensure_defaults():
    """Ensure singleton UserSettings and starter custom rewards exist."""
    if UserSettings.query.first() is None:
        db.session.add(UserSettings())
        db.session.commit()

    if CustomReward.query.count() == 0:
        starter_rewards = [
            CustomReward(
                title="Specialty Coffee Treat",
                description="Reward yourself after finishing your first book!",
                target_type="books",
                target_value=1,
            ),
            CustomReward(
                title="Movie Night",
                description="Unlocked when you build a 7-day reading streak.",
                target_type="streak",
                target_value=7,
            ),
            CustomReward(
                title="Buy a New Book",
                description="Read 500 total pages to earn your next book.",
                target_type="pages",
                target_value=500,
            ),
        ]
        db.session.add_all(starter_rewards)
        db.session.commit()
