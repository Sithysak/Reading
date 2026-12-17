from datetime import datetime, timedelta
from app.models import Book, ReadingSession, UserSettings


BADGE_DEFINITIONS = [
    {
        "id": "first_session",
        "name": "First Step",
        "icon": "🌱",
        "description": "Complete your very first reading session.",
        "check": lambda stats: stats["total_sessions"] >= 1,
    },
    {
        "id": "streak_3",
        "name": "3-Day Spark",
        "icon": "🔥",
        "description": "Read 3 days in a row.",
        "check": lambda stats: stats["best_streak"] >= 3,
    },
    {
        "id": "streak_7",
        "name": "Weekly Habit",
        "icon": "⚡",
        "description": "Maintain a 7-day reading streak.",
        "check": lambda stats: stats["best_streak"] >= 7,
    },
    {
        "id": "pages_100",
        "name": "Century Reader",
        "icon": "📖",
        "description": "Read 100 total pages.",
        "check": lambda stats: stats["total_pages"] >= 100,
    },
    {
        "id": "pages_500",
        "name": "Page Turner",
        "icon": "📚",
        "description": "Read 500 total pages.",
        "check": lambda stats: stats["total_pages"] >= 500,
    },
    {
        "id": "first_book",
        "name": "Finisher",
        "icon": "🏆",
        "description": "Finish your first complete book.",
        "check": lambda stats: stats["books_finished"] >= 1,
    },
    {
        "id": "books_5",
        "name": "Bookworm",
        "icon": "🦉",
        "description": "Finish 5 books.",
        "check": lambda stats: stats["books_finished"] >= 5,
    },
    {
        "id": "hours_10",
        "name": "Deep Focus",
        "icon": "⏳",
        "description": "Log 10 hours (600 minutes) of reading.",
        "check": lambda stats: stats["total_minutes"] >= 600,
    },
]


def _calculate_streaks(session_dates):
    if not session_dates:
        return 0, 0

    unique_days = sorted(set(session_dates))
    today = datetime.utcnow().date()

    # Best streak
    best = 1
    run = 1
    for i in range(1, len(unique_days)):
        if unique_days[i] == unique_days[i - 1] + timedelta(days=1):
            run += 1
            best = max(best, run)
        else:
            run = 1

    # Current streak (active if read today or yesterday)
    day_set = set(unique_days)
    current = 0
    cursor = today if today in day_set else today - timedelta(days=1)
    while cursor in day_set:
        current += 1
        cursor -= timedelta(days=1)

    return current, best


def get_reading_stats():
    sessions = ReadingSession.query.all()
    books = Book.query.all()
    settings = UserSettings.query.first() or UserSettings()

    today = datetime.utcnow().date()
    today_sessions = [s for s in sessions if s.created_at.date() == today]

    today_minutes = sum(s.duration_minutes for s in today_sessions)
    today_pages = sum(s.pages_read for s in today_sessions)

    total_minutes = sum(s.duration_minutes for s in sessions)
    total_pages = sum(s.pages_read for s in sessions)
    total_sessions = len(sessions)
    books_finished = sum(1 for b in books if b.status == "finished")
    books_reading = sum(1 for b in books if b.status == "reading")

    current_streak, best_streak = _calculate_streaks([s.created_at.date() for s in sessions])

    # XP formula: 2 XP per minute + 3 XP per page + 150 XP per finished book
    xp = (total_minutes * 2) + (total_pages * 3) + (books_finished * 150)
    level = (xp // 250) + 1
    xp_in_level = xp % 250
    xp_for_next = 250
    level_progress = int(round((xp_in_level / xp_for_next) * 100))

    daily_goal_minutes = max(1, settings.daily_goal_minutes)
    daily_goal_pages = max(1, settings.daily_goal_pages)
    today_goal_pct = min(100, int(round((today_minutes / daily_goal_minutes) * 100)))
    goal_met_today = today_minutes >= daily_goal_minutes or today_pages >= daily_goal_pages

    # Last 7 days activity for mini chart
    last_7_days = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        day_mins = sum(s.duration_minutes for s in sessions if s.created_at.date() == day)
        day_pgs = sum(s.pages_read for s in sessions if s.created_at.date() == day)
        last_7_days.append(
            {
                "label": day.strftime("%a"),
                "date": day.isoformat(),
                "minutes": day_mins,
                "pages": day_pgs,
                "pct": min(100, int(round((day_mins / daily_goal_minutes) * 100))) if day_mins else 0,
            }
        )

    stats = {
        "today_minutes": today_minutes,
        "today_pages": today_pages,
        "daily_goal_minutes": daily_goal_minutes,
        "daily_goal_pages": daily_goal_pages,
        "today_goal_pct": today_goal_pct,
        "goal_met_today": goal_met_today,
        "total_minutes": total_minutes,
        "total_pages": total_pages,
        "total_sessions": total_sessions,
        "books_total": len(books),
        "books_reading": books_reading,
        "books_finished": books_finished,
        "current_streak": current_streak,
        "best_streak": best_streak,
        "xp": xp,
        "level": level,
        "xp_in_level": xp_in_level,
        "xp_for_next": xp_for_next,
        "level_progress": level_progress,
        "last_7_days": last_7_days,
    }

    badges = []
    for b in BADGE_DEFINITIONS:
        badges.append(
            {
                "id": b["id"],
                "name": b["name"],
                "icon": b["icon"],
                "description": b["description"],
                "unlocked": bool(b["check"](stats)),
            }
        )

    stats["badges"] = badges
    stats["unlocked_badges_count"] = sum(1 for b in badges if b["unlocked"])
    return stats


def get_reward_progress(reward, stats):
    mapping = {
        "xp": stats["xp"],
        "books": stats["books_finished"],
        "pages": stats["total_pages"],
        "streak": stats["best_streak"],
    }
    current = mapping.get(reward.target_type, 0)
    target = max(1, reward.target_value)
    pct = min(100, int(round((current / target) * 100)))
    return {
        "current": current,
        "target": target,
        "percent": pct,
        "unlocked": current >= target,
    }
