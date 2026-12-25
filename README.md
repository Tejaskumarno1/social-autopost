# Autopost: YouTube ↔ Instagram

Free, hands-off cross-posting. See `docs/PRD.md` (what and why) and `docs/ARCHITECTURE.md` (how).

- New YouTube Short → Instagram Reel
- Every new YouTube video → Instagram Story ("new video is live")
- New Instagram Reel → YouTube Short

> Status: code written but **not yet tested against live accounts**. Publishing is disabled by default. Test the connections in dry-run mode first.

## Files
| File | Purpose |
|------|---------|
| `crosspost.py` | The back end (run every 15 min by GitHub Actions) |
| `.github/workflows/crosspost.yml` | Schedule and secrets wiring |
| `state.json` | What has been handled and recent activity |
| `index.html` | Dashboard (GitHub Pages) |
| `get_youtube_token.py` | One-time YouTube login helper |
| `docs/` | PRD and architecture |

## Setup (one time)
### 1. Instagram
1. Switch to a **Professional** account (Business or Creator) and link it to a Facebook Page.
2. At developers.facebook.com create an app; add yourself as a tester.
3. In Graph API Explorer, generate a user token with `instagram_basic`, `instagram_content_publish`, `pages_show_list`, `pages_read_engagement`; exchange it for a long-lived token.
4. `GET /me/accounts` returns your Page and its **Page access token** (use this as `IG_ACCESS_TOKEN`; it does not expire when derived from a long-lived token).
5. `GET /{page-id}?fields=instagram_business_account` gives your **`IG_USER_ID`**.

### 2. YouTube
1. At console.cloud.google.com create a project and enable **YouTube Data API v3**.
2. Create an OAuth client of type **Desktop app**; download it as `client_secret.json` (keep it private).
3. Set the consent screen to **In production**.
4. Run `python get_youtube_token.py client_secret.json` and log in as the channel owner. It prints `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`.
5. Request Google's API compliance audit so uploads can be public (until then uploads are private).
6. Find your `YT_CHANNEL_ID` (starts with `UC…`) in YouTube Studio → Settings → Channel → Advanced.

### 3. GitHub
1. Create a **public** repo and push this folder.
2. Settings → Secrets and variables → Actions → add: `YT_CHANNEL_ID`, `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`, `IG_ACCESS_TOKEN`, `IG_USER_ID` (optional: `YT_COOKIES`).
3. Settings → Pages → deploy from branch `main`, root. Your dashboard appears at `https://USER.github.io/REPO/`.
4. Actions tab → **crosspost** → Run workflow. Leave **dry_run** checked to validate YouTube OAuth and read both feeds without uploading or altering state.
5. Only when you intentionally want this separate bot to publish, set the repository Actions variable `CROSSPOST_LIVE_ENABLED` to `true`. Scheduled runs then publish; a manual live run also requires clearing **dry_run**. The first live run records existing content without posting.
6. Missing credentials are reported as a blocked workflow with their names (never values). A failed preflight cannot publish or alter state.

## Local testing
```bash
pip install -r requirements.txt
# Set all six required credentials above. Dry run is the default; only DRY_RUN=0 enables local publishing.
python crosspost.py
python -m http.server 8000   # then open http://localhost:8000
```
ffmpeg must be installed locally for Story generation.

## Never commit
`client_secret*.json`, tokens, cookies. They belong in GitHub Secrets only.

**Paused by default:** scheduled jobs are skipped while the repository variable CROSSPOST_LIVE_ENABLED is unset or not exactly true. Missing Instagram secrets can be configured later. A manual dry run still validates the configuration and explicitly reports any missing names; it does not publish or update state. Do not enable live mode until both providers are verified and the owner approves automatic publishing.