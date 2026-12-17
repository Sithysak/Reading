# PagePulse — Personal Reading Tracker (Flask PWA)

Track your books, reading sessions, daily goals, streaks, XP/badges, custom rewards, and reminder alerts across your **Mac M1 Pro**, **Samsung phone**, and **Dell laptop**.

## Features
- **Library Management:** Add books manually or auto-fill covers & page counts via Open Library.
- **Reading Timer & Logger:** Built-in stopwatch timer that automatically updates page progress and marks finished books.
- **Rewards & Gamification:** Reading streaks, XP & levels, 8 unlockable milestone badges, and custom personal rewards.
- **Alerts & Reminders:** Configurable daily goals, reminder schedule, browser alerts, and Web Push support (`/api/cron/reminders`).
- **Installable PWA:** Works as a Home Screen app on Samsung (Android Chrome) and desktop browsers.

## Run Locally (Mac / Windows)

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python3 run.py
```

Open `http://localhost:5001` in your browser.

## Push to GitHub

1. Create a new **empty** repository on GitHub (do not initialize with README or `.gitignore`).
2. Run:
   ```bash
   git remote add origin https://github.com/<YOUR_USERNAME>/<YOUR_REPO>.git
   git push -u origin main
   ```

## Free Auto-Hosting (Vercel + Supabase)

1. **Free Database (Supabase):**
   - Create a free project at [supabase.com](https://supabase.com).
   - Go to **Project Settings → Database → Connection string (URI)** (use the Transaction Pooler URI on port `6543`).
2. **Free Auto-Deploy (Vercel):**
   - Sign in at [vercel.com](https://vercel.com) and click **Add New Project → Import** your GitHub repo.
   - Add Environment Variables:
     - `DATABASE_URL` = your Supabase PostgreSQL URI
     - `SECRET_KEY` = any random string
     - *(Optional for background push notifications)* `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_CLAIMS_EMAIL`, `CRON_SECRET`
   - Click **Deploy**. Every `git push` will auto-deploy!
3. **Install on Samsung Phone:**
   - Open your Vercel URL in Chrome → tap **⋮ → Add to Home screen → Install**.
   - Open the app → go to **Alerts** → tap **Enable Alerts**.
