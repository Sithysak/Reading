import json
import os
import urllib.parse
import urllib.request
from datetime import datetime
from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from app import db
from app.models import (
    Book,
    CustomReward,
    PdfAnnotation,
    PdfClip,
    PushSubscription,
    ReadingSession,
    UserSettings,
)
from app.gamification import get_reading_stats, get_reward_progress

bp = Blueprint("main", __name__)


@bp.app_context_processor
def inject_globals():
    settings = UserSettings.query.first()
    return {
        "app_settings": settings,
        "vapid_public_key": os.environ.get("VAPID_PUBLIC_KEY", ""),
    }


@bp.route("/sw.js")
def service_worker():
    """Serve service worker from root so PWA scope covers the whole app."""
    return send_from_directory(
        os.path.join(current_app.root_path, "static"),
        "sw.js",
        mimetype="application/javascript",
    )


@bp.route("/manifest.json")
def manifest():
    return send_from_directory(
        os.path.join(current_app.root_path, "static"),
        "manifest.json",
        mimetype="application/manifest+json",
    )


@bp.route("/")
def dashboard():
    stats = get_reading_stats()
    active_books = (
        Book.query.filter_by(status="reading")
        .order_by(Book.created_at.desc())
        .all()
    )
    recent_sessions = (
        ReadingSession.query.order_by(ReadingSession.created_at.desc()).limit(6).all()
    )
    return render_template(
        "dashboard.html",
        stats=stats,
        active_books=active_books,
        recent_sessions=recent_sessions,
    )


@bp.route("/library")
def library():
    status_filter = request.args.get("status", "all")
    query = Book.query
    if status_filter in ("reading", "to_read", "finished"):
        query = query.filter_by(status=status_filter)
    books = query.order_by(Book.created_at.desc()).all()
    return render_template("library.html", books=books, status_filter=status_filter)


@bp.route("/books/add", methods=["POST"])
def add_book():
    title = request.form.get("title", "").strip()
    author = request.form.get("author", "").strip() or "Unknown Author"
    total_pages = max(1, int(request.form.get("total_pages", 200) or 200))
    current_page = max(0, int(request.form.get("current_page", 0) or 0))
    current_page = min(current_page, total_pages)
    status = request.form.get("status", "reading")
    if status not in ("to_read", "reading", "finished"):
        status = "reading"
    if current_page >= total_pages:
        status = "finished"
    cover_url = request.form.get("cover_url", "").strip()
    notes = request.form.get("notes", "").strip()

    if not title:
        flash("Please enter a book title.", "error")
        return redirect(url_for("main.library"))

    now = datetime.utcnow()
    book = Book(
        title=title,
        author=author,
        total_pages=total_pages,
        current_page=current_page,
        status=status,
        cover_url=cover_url,
        notes=notes,
        started_at=now if status in ("reading", "finished") else None,
        finished_at=now if status == "finished" else None,
    )
    db.session.add(book)
    db.session.commit()
    flash(f'Added "{book.title}" to your library!', "success")
    return redirect(url_for("main.library"))


@bp.route("/books/<int:book_id>/update", methods=["POST"])
def update_book(book_id):
    book = Book.query.get_or_404(book_id)
    book.title = request.form.get("title", book.title).strip() or book.title
    book.author = request.form.get("author", book.author).strip() or "Unknown Author"
    book.total_pages = max(1, int(request.form.get("total_pages", book.total_pages) or book.total_pages))
    new_page = max(0, int(request.form.get("current_page", book.current_page) or 0))
    book.current_page = min(new_page, book.total_pages)
    status = request.form.get("status", book.status)
    if status in ("to_read", "reading", "finished"):
        book.status = status
    if book.current_page >= book.total_pages:
        book.status = "finished"
        book.finished_at = book.finished_at or datetime.utcnow()
    elif book.status == "reading" and not book.started_at:
        book.started_at = datetime.utcnow()

    book.notes = request.form.get("notes", book.notes).strip()
    db.session.commit()
    flash(f'Updated "{book.title}".', "success")
    return redirect(request.referrer or url_for("main.library"))


@bp.route("/books/<int:book_id>/delete", methods=["POST"])
def delete_book(book_id):
    book = Book.query.get_or_404(book_id)
    title = book.title
    db.session.delete(book)
    db.session.commit()
    flash(f'Removed "{title}".', "info")
    return redirect(url_for("main.library"))


@bp.route("/read")
def read_session():
    book_id = request.args.get("book_id", type=int)
    books = Book.query.order_by(
        db.case((Book.status == "reading", 0), (Book.status == "to_read", 1), else_=2),
        Book.created_at.desc(),
    ).all()
    selected_book = Book.query.get(book_id) if book_id else (books[0] if books else None)
    stats = get_reading_stats()
    return render_template(
        "read.html",
        books=books,
        selected_book=selected_book,
        stats=stats,
    )


@bp.route("/sessions/log", methods=["POST"])
def log_session():
    book_id = request.form.get("book_id", type=int)
    book = Book.query.get_or_404(book_id)

    end_page = max(0, int(request.form.get("end_page", book.current_page) or book.current_page))
    end_page = min(end_page, book.total_pages)
    duration_minutes = max(1, int(request.form.get("duration_minutes", 1) or 1))
    note = request.form.get("note", "").strip()

    start_page = book.current_page
    pages_read = max(0, end_page - start_page)

    session = ReadingSession(
        book_id=book.id,
        start_page=start_page,
        end_page=end_page,
        pages_read=pages_read,
        duration_minutes=duration_minutes,
        note=note,
    )
    db.session.add(session)

    book.current_page = end_page
    if not book.started_at:
        book.started_at = datetime.utcnow()
    if book.current_page >= book.total_pages:
        book.status = "finished"
        book.finished_at = datetime.utcnow()
        flash(f'🎉 Congrats! You finished "{book.title}" (+150 bonus XP)!', "success")
    else:
        book.status = "reading"
        earned_xp = (duration_minutes * 2) + (pages_read * 3)
        flash(
            f'Logged {duration_minutes} min & {pages_read} pages in "{book.title}" (+{earned_xp} XP)!',
            "success",
        )

    db.session.commit()
    return redirect(url_for("main.dashboard"))


@bp.route("/rewards")
def rewards():
    stats = get_reading_stats()
    custom_rewards = CustomReward.query.order_by(
        CustomReward.claimed.asc(), CustomReward.created_at.desc()
    ).all()
    reward_items = [
        {"reward": r, "progress": get_reward_progress(r, stats)} for r in custom_rewards
    ]
    return render_template("rewards.html", stats=stats, reward_items=reward_items)


@bp.route("/rewards/add", methods=["POST"])
def add_reward():
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    target_type = request.form.get("target_type", "xp")
    if target_type not in ("xp", "books", "pages", "streak"):
        target_type = "xp"
    target_value = max(1, int(request.form.get("target_value", 100) or 100))

    if not title:
        flash("Please enter a reward title.", "error")
        return redirect(url_for("main.rewards"))

    db.session.add(
        CustomReward(
            title=title,
            description=description,
            target_type=target_type,
            target_value=target_value,
        )
    )
    db.session.commit()
    flash(f'Created custom reward "{title}"!', "success")
    return redirect(url_for("main.rewards"))


@bp.route("/rewards/<int:reward_id>/claim", methods=["POST"])
def claim_reward(reward_id):
    reward = CustomReward.query.get_or_404(reward_id)
    reward.claimed = not reward.claimed
    reward.claimed_at = datetime.utcnow() if reward.claimed else None
    db.session.commit()
    if reward.claimed:
        flash(f'🎁 Claimed reward: "{reward.title}"! Enjoy it!', "success")
    return redirect(url_for("main.rewards"))


@bp.route("/rewards/<int:reward_id>/delete", methods=["POST"])
def delete_reward(reward_id):
    reward = CustomReward.query.get_or_404(reward_id)
    db.session.delete(reward)
    db.session.commit()
    flash("Reward deleted.", "info")
    return redirect(url_for("main.rewards"))


@bp.route("/settings", methods=["GET", "POST"])
def settings():
    user_settings = UserSettings.query.first()
    if request.method == "POST":
        user_settings.daily_goal_minutes = max(
            5, int(request.form.get("daily_goal_minutes", 20) or 20)
        )
        user_settings.daily_goal_pages = max(
            1, int(request.form.get("daily_goal_pages", 15) or 15)
        )
        user_settings.reminder_enabled = "reminder_enabled" in request.form
        user_settings.reminder_time = request.form.get("reminder_time", "21:00").strip() or "21:00"
        user_settings.streak_alert_enabled = "streak_alert_enabled" in request.form
        user_settings.timezone_name = request.form.get("timezone_name", "Asia/Bangkok").strip()
        db.session.commit()
        flash("Settings & reminder schedule saved!", "success")
        return redirect(url_for("main.settings"))

    subscriptions = PushSubscription.query.order_by(PushSubscription.created_at.desc()).all()
    return render_template("settings.html", settings=user_settings, subscriptions=subscriptions)


@bp.route("/api/books/search")
def search_books_api():
    """Search Open Library API to auto-fill title, author, pages, and cover."""
    q = request.args.get("q", "").strip()
    if not q or len(q) < 2:
        return jsonify({"results": []})

    url = (
        "https://openlibrary.org/search.json?q="
        + urllib.parse.quote(q)
        + "&limit=6&fields=title,author_name,number_of_pages_median,cover_i"
    )
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ReadingTrackerPWA/1.0"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        results = []
        for doc in data.get("docs", []):
            cover_id = doc.get("cover_i")
            results.append(
                {
                    "title": doc.get("title", ""),
                    "author": (doc.get("author_name") or ["Unknown Author"])[0],
                    "total_pages": doc.get("number_of_pages_median") or 200,
                    "cover_url": f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg"
                    if cover_id
                    else "",
                }
            )
        return jsonify({"results": results})
    except Exception as exc:
        return jsonify({"results": [], "error": str(exc)}), 200


@bp.route("/api/push/subscribe", methods=["POST"])
def push_subscribe():
    data = request.get_json(silent=True) or {}
    endpoint = data.get("endpoint")
    keys = data.get("keys") or {}
    p256dh = keys.get("p256dh")
    auth = keys.get("auth")
    device_label = data.get("device_label", "Browser Device")[:120]

    if not endpoint or not p256dh or not auth:
        return jsonify({"ok": False, "error": "Invalid subscription payload"}), 400

    existing = PushSubscription.query.filter_by(endpoint=endpoint).first()
    if existing:
        existing.p256dh = p256dh
        existing.auth = auth
        existing.device_label = device_label
    else:
        db.session.add(
            PushSubscription(
                endpoint=endpoint,
                p256dh=p256dh,
                auth=auth,
                device_label=device_label,
            )
        )
    db.session.commit()
    return jsonify({"ok": True})


@bp.route("/api/cron/reminders", methods=["GET", "POST"])
def cron_reminders():
    """Triggered by Vercel Cron or GitHub Actions to send Web Push reminders."""
    expected_secret = os.environ.get("CRON_SECRET", "").strip()
    if expected_secret:
        auth_header = request.headers.get("Authorization", "")
        token = request.args.get("secret", "")
        if auth_header != f"Bearer {expected_secret}" and token != expected_secret:
            return jsonify({"ok": False, "error": "Unauthorized"}), 401

    user_settings = UserSettings.query.first()
    if not user_settings or not user_settings.reminder_enabled:
        return jsonify({"ok": True, "sent": 0, "reason": "Reminders disabled"})

    stats = get_reading_stats()
    if stats["goal_met_today"]:
        return jsonify({"ok": True, "sent": 0, "reason": "Daily goal already met"})

    vapid_private = os.environ.get("VAPID_PRIVATE_KEY", "").strip()
    vapid_email = os.environ.get("VAPID_CLAIMS_EMAIL", "mailto:reader@example.com").strip()
    if not vapid_private:
        return jsonify({"ok": False, "sent": 0, "reason": "VAPID_PRIVATE_KEY not configured"})

    try:
        from pywebpush import webpush, WebPushException
    except ImportError:
        return jsonify({"ok": False, "sent": 0, "reason": "pywebpush not installed"})

    remaining = max(1, stats["daily_goal_minutes"] - stats["today_minutes"])
    title = "Time to Read!"
    body = f"Read {remaining} more min today to keep your {stats['current_streak']}-day streak alive!"

    payload = json.dumps({"title": title, "body": body, "url": "/read"})
    sent = 0
    for sub in PushSubscription.query.all():
        try:
            webpush(
                subscription_info={
                    "endpoint": sub.endpoint,
                    "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
                },
                data=payload,
                vapid_private_key=vapid_private,
                vapid_claims={"sub": vapid_email},
            )
            sent += 1
        except WebPushException as exc:
            if exc.response is not None and exc.response.status_code in (404, 410):
                db.session.delete(sub)
    db.session.commit()
    return jsonify({"ok": True, "sent": sent})


@bp.route("/pdf")
@bp.route("/books/<int:book_id>/pdf")
def pdf_reader(book_id=None):
    books = Book.query.order_by(
        db.case((Book.status == "reading", 0), (Book.status == "to_read", 1), else_=2),
        Book.created_at.desc(),
    ).all()
    selected_book = Book.query.get(book_id) if book_id else (books[0] if books else None)
    clips = selected_book.clips if selected_book else []
    return render_template(
        "pdf_reader.html",
        books=books,
        selected_book=selected_book,
        clips=clips,
    )


@bp.route("/api/books/<int:book_id>/pdf/progress", methods=["POST"])
def pdf_update_progress(book_id):
    book = Book.query.get_or_404(book_id)
    data = request.get_json(silent=True) or {}

    if data.get("total_pages"):
        total_pages = max(1, int(data["total_pages"]))
        book.total_pages = total_pages

    if data.get("current_page") is not None:
        current_page = max(0, min(int(data["current_page"]), book.total_pages))
        book.current_page = current_page
        if not book.started_at:
            book.started_at = datetime.utcnow()
        if book.current_page >= book.total_pages:
            book.status = "finished"
            book.finished_at = book.finished_at or datetime.utcnow()
        elif book.status == "to_read" and current_page > 0:
            book.status = "reading"

    db.session.commit()
    return jsonify({"ok": True, "book": book.to_dict()})


@bp.route("/api/books/<int:book_id>/annotations/<int:page_number>", methods=["GET", "POST"])
def pdf_page_annotations(book_id, page_number):
    Book.query.get_or_404(book_id)
    page_number = max(1, page_number)

    if request.method == "GET":
        ann = PdfAnnotation.query.filter_by(book_id=book_id, page_number=page_number).first()
        strokes = json.loads(ann.strokes_json) if ann else []
        return jsonify({"ok": True, "page_number": page_number, "strokes": strokes})

    data = request.get_json(silent=True) or {}
    strokes = data.get("strokes", [])
    if not isinstance(strokes, list):
        return jsonify({"ok": False, "error": "strokes must be a list"}), 400

    ann = PdfAnnotation.query.filter_by(book_id=book_id, page_number=page_number).first()
    if ann:
        ann.strokes_json = json.dumps(strokes)
        ann.updated_at = datetime.utcnow()
    else:
        ann = PdfAnnotation(
            book_id=book_id,
            page_number=page_number,
            strokes_json=json.dumps(strokes),
        )
        db.session.add(ann)
    db.session.commit()
    return jsonify({"ok": True, "count": len(strokes)})


@bp.route("/api/books/<int:book_id>/clips", methods=["GET", "POST"])
def pdf_clips(book_id):
    book = Book.query.get_or_404(book_id)

    if request.method == "GET":
        return jsonify({"ok": True, "clips": [c.to_dict() for c in book.clips]})

    data = request.get_json(silent=True) or {}
    page_number = max(1, int(data.get("page_number", 1) or 1))
    label = (data.get("label") or f"Page {page_number} Bookmark").strip()[:200]
    note = (data.get("note") or "").strip()

    clip = PdfClip(
        book_id=book.id,
        page_number=page_number,
        label=label,
        note=note,
    )
    db.session.add(clip)

    # Sync book progress to clipped page
    book.current_page = min(page_number, max(book.total_pages, page_number))
    if page_number > book.total_pages:
        book.total_pages = page_number
    if not book.started_at:
        book.started_at = datetime.utcnow()
    if book.status == "to_read":
        book.status = "reading"

    db.session.commit()
    return jsonify({"ok": True, "clip": clip.to_dict(), "book": book.to_dict()})


@bp.route("/api/clips/<int:clip_id>", methods=["DELETE"])
def delete_pdf_clip(clip_id):
    clip = PdfClip.query.get_or_404(clip_id)
    db.session.delete(clip)
    db.session.commit()
    return jsonify({"ok": True})
