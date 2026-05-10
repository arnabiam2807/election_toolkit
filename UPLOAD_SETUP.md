# Setup Guide — Upload App + Auto-Deploy

This walks you through getting the password-protected upload page live on the internet, with the public site auto-rebuilding whenever you upload new data.

**What you'll have at the end:**
- A public website (free hosting on GitHub Pages)
- A separate password-protected upload page (free hosting on Streamlit Cloud)
- When you upload data, the site rebuilds automatically in 2–5 minutes

**Time:** About 45 minutes if you've never done this before.

---

## Prerequisites

- Your `eci_toolkit` folder running locally (we did this earlier)
- A GitHub account
- A Streamlit Cloud account (free, sign up with GitHub at streamlit.io)
- 5 minutes to create a "Personal Access Token" on GitHub

---

## Part 1: Push everything to GitHub

If you haven't already pushed to GitHub:

1. **Open GitHub Desktop.** If you don't have it, download from `desktop.github.com` and sign in.

2. **Add your `eci_toolkit` folder.** File → Add Local Repository → Choose. Click "Create a repository" if asked.

3. **Publish.** Click the "Publish repository" button at the top. Pick a name (like `india-election-analyzer`), keep it Public, click Publish.

You should now see your code at `github.com/YOUR_USERNAME/india-election-analyzer`.

---

## Part 2: Get a GitHub Personal Access Token

This is the password your upload app will use to commit files to GitHub.

1. Go to **github.com**, click your profile picture (top right) → **Settings**.

2. Scroll down the left sidebar to **Developer settings** (very bottom).

3. Click **Personal access tokens** → **Tokens (classic)** → **Generate new token (classic)**.

4. Set:
   - **Note:** "Election analyzer upload"
   - **Expiration:** 90 days (or longer)
   - **Scopes:** check the **`repo`** box (the whole top section).

5. Click **Generate token** at the bottom.

6. **Copy the token immediately** — it starts with `ghp_`. You won't see it again. Paste it into a notes file temporarily.

---

## Part 3: Deploy the Upload App to Streamlit Cloud

1. Go to **streamlit.io/cloud**, sign in with GitHub.

2. Click **New app** (or "Create app").

3. Fill in:
   - **Repository:** `YOUR_USERNAME/india-election-analyzer`
   - **Branch:** `main`
   - **Main file path:** `upload_app.py`

4. Click **Advanced settings** → **Secrets**. Paste this exactly, replacing the placeholders:

   ```toml
   [auth]
   password = "pick-a-strong-password-here"

   [github]
   repo = "YOUR_USERNAME/india-election-analyzer"
   token = "ghp_paste_your_token_from_part_2_here"
   branch = "main"
   ```

   Pick a strong password — anyone who has it can upload data.

5. Click **Deploy**. Wait ~1–2 minutes.

6. You'll get a URL like `https://india-election-analyzer-upload.streamlit.app`. **Bookmark this** — it's your private upload page.

---

## Part 4: Enable GitHub Pages (the public site)

1. Go to your repo on github.com → **Settings** → **Pages**.

2. Under **Source**, select **Deploy from a branch**.

3. Under **Branch**, select **gh-pages** (it'll exist after the first auto-build runs). If `gh-pages` isn't listed yet, save with `main` first, then come back after Part 5 finishes.

4. Click **Save**.

---

## Part 5: Trigger the first build

The GitHub Action will rebuild and deploy automatically when you upload data. To kick off the first build manually:

1. Go to your repo on github.com → **Actions** tab.

2. You should see "Build and deploy site" in the left sidebar. Click it.

3. Click **Run workflow** (right side) → **Run workflow** (green button).

4. Wait 3–5 minutes. The action runs `build_site_from_state_data.py` (which falls back to demo data if `state_data/` is empty), then pushes to `gh-pages`.

5. Once it shows ✅ green, go back to **Settings → Pages**. You'll see your live URL: `https://YOUR_USERNAME.github.io/india-election-analyzer/`.

---

## Part 6: Try the workflow end to end

1. Open your upload page (the Streamlit URL from Part 3).

2. Enter your password.

3. Pick a state, e.g. **West Bengal**, year **2021**.

4. Under "Election results CSV", upload a real WB 2021 results file from LokDhaba (or just any CSV for testing).

5. Click "Save Election results CSV".

6. You should see a green ✓ saying "committed to YOUR_USERNAME/india-election-analyzer@<sha>".

7. Go to your repo's **Actions** tab. A new build should start within 30 seconds.

8. After it finishes (3–5 min), refresh your public site. Your new state appears.

---

## Troubleshooting

**"Save failed" with a 401/403 error:** Token is wrong, expired, or missing `repo` scope. Regenerate (Part 2) and paste into Streamlit secrets again.

**Action fails on "Build site from uploaded data":** A CSV column probably doesn't match what the toolkit expects. Click into the failed run on the Actions page to see the error. Common fix: rename a column.

**Site doesn't update after action succeeds:** Check Settings → Pages. If "branch" shows `gh-pages` but the URL says "deploying", wait another 2 minutes. GitHub Pages caches.

**Streamlit app went to sleep:** Free Streamlit Cloud suspends apps after a week of inactivity. Visit the URL — it'll wake up in 30 seconds.

---

## When you're ready

Tell me **"upload deployed"** and I'll walk you through getting real West Bengal data into the system. The upload page makes it dramatically simpler than what we discussed before.

---

## What's new (multi-survey + booth + news)

The upload app now supports three additional things on top of the basic CSVs:

### Multiple Lokniti PDFs (time-series comparison)

In the upload page, find **"Lokniti CSDS post-poll PDF (one or more — for time series)"**.
Pick the survey year (e.g. 2016, 2021, 2024), drop the PDF, click Save.

Upload one PDF per survey year. The Deep Survey tab will show a "Survey-over-survey
comparison" table at the top with sample size, state govt. satisfaction, top
leader, and top issue across all uploaded surveys. The detail charts on that tab
use the most recent survey by default.

File-naming convention (auto-handled by the app): `lokniti_2016.pdf`, `lokniti_2021.pdf`, etc.

### Form 20 booth-level (per-AC) PDFs

In the upload page, find **"Form 20 booth-level PDF (per constituency)"**.
Enter the AC number (1, 2, 3...), drop the Form 20 PDF, click Save.

You'd upload one PDF per AC. For West Bengal (294 ACs), this is a lot — but
even a few flagship ACs are useful. The seat detail page (e.g. `seat_47.html`)
will show:
- Total booths won per party
- Top 10 closest booths (where the margin was tightest)

**Important caveats:**
- Form 20 PDFs are state-CEO-specific. The standard text-PDF format works.
- Older ACs (before ~2019) often have scanned image PDFs. These need OCR (e.g.
  via tesseract) before this parser can read them. Drop them in anyway —
  the parser will skip with an error message rather than break the build.
- Booth votes are tagged by candidate. To resolve candidate → party mapping,
  the parser uses the `results.csv` for that AC (uploaded earlier).

### News headlines

For real states (anything that's not flagged as `is_demo`), the build
automatically pulls news headlines from public RSS feeds of major
English-language Indian outlets (The Hindu, Indian Express, Scroll, The Wire,
The Print, Frontline). Headlines are filtered by state-name keywords.

**No sentiment analysis. No opinion summaries.** Just a list of headlines
grouped by date with source attribution and a link to read the original.
This is a **public** tab (no password needed) — anyone can browse it.

If a feed is offline at build time, that source is silently skipped. The
build never fails because of news.

---

## Public site password (the two-tier gate)

Public visitors can browse: **Overview, Seats, Parties, Findings, News**
without a password. These pages give the basic story.

**Detail pages are password-protected**: Demographics, Gender, Swing, SIR Impact,
Survey, Deep Survey, Strengths & Weaknesses, district drill-downs, seat
drill-downs. Visitors hit a lock screen and can enter the password to unlock.
Once unlocked on a device, the detail pages stay accessible (browser remembers).

**Default password: `demo2026`**. Change before publishing:
```bash
SITE_PASSWORD="your-strong-password" python build_site.py
```

Or set `SITE_PASSWORD` as a GitHub Actions secret and update the workflow to use it.

---

## Adding the Admin link to your website

Once your Streamlit upload app is live (Phase 3), add its URL to your website
so the "🔒 Admin" button appears in the top-right header. Click → opens upload
page in a new tab.

**Two ways to do this:**

### Method 1: Set as a GitHub Actions secret (recommended)

This way your auto-rebuilds always include the Admin link.

1. Go to your GitHub repo → **Settings** → **Secrets and variables** → **Actions**
2. Click **New repository secret**
3. Name: `ADMIN_URL`
4. Value: your Streamlit URL, e.g. `https://your-app.streamlit.app`
5. Click **Add secret**
6. While you're there, also add `SITE_PASSWORD` for the detail-page password
7. Trigger a rebuild (Actions tab → Build and deploy site → Run workflow)

### Method 2: Run locally with env var (for testing)

```bash
ADMIN_URL="https://your-app.streamlit.app" python3 build_site.py
```

Or both:
```bash
SITE_PASSWORD="strong-pass" ADMIN_URL="https://your-app.streamlit.app" python3 build_site.py
```
