# Architecture: Autopost

Companion to `PRD.md`. Describes how the system is built so future work can start from here.

## 1. Overview
A stateless Python job runs every 15 minutes on GitHub Actions. It compares the current YouTube and Instagram content with a list of already-handled IDs, cross-posts anything new, and commits the updated list back to the repo. A static dashboard on GitHub Pages reads that same file. There is no server and no database.

```
            ┌──────────────────────── GitHub repo ────────────────────────┐
            │                                                              │
 cron 15min │  .github/workflows/crosspost.yml                             │
 ─────────► │        │ runs                                                │
            │        ▼                                                     │
            │   crosspost.py ──reads/writes──► state.json ◄── fetch ── index.html (GitHub Pages)
            │     │      │                                                 │
            └─────┼──────┼─────────────────────────────────────────────────┘
                  │      │
        RSS+yt-dlp│      │ Graph API (media, media_publish, resumable upload)
                  ▼      ▼
              YouTube   Instagram
                  ▲
                  └── YouTube Data API v3 (videos.insert, OAuth refresh token)
```

## 2. Components
| Component | File | Responsibility |
|-----------|------|----------------|
| Orchestrator | `crosspost.py` | Both sync directions, state, history, logging. |
| Scheduler/runner | `.github/workflows/crosspost.yml` | Cron trigger, env/secrets, installs deps, runs script, commits `state.json`. |
| State store | `state.json` | `initialized`, `yt_seen[]`, `ig_seen[]`, `history[]` (last 50), `last_run`. |
| Dashboard | `index.html` | Static page; fetches `state.json`; no build step. |
| Auth helper | `get_youtube_token.py` | One-time local OAuth login that prints the YouTube refresh token. |
| Docs | `docs/PRD.md`, `docs/ARCHITECTURE.md`, `README.md` | Requirements, design, setup steps. |

## 3. Data flows
### 3.1 YouTube → Instagram
1. `yt_latest_videos()` reads the channel RSS feed (no key, no quota).
2. For each ID not in `yt_seen`: add to `yt_seen` immediately.
3. `yt_video_meta()` (yt-dlp) → width, height, duration → Short if vertical and ≤ 90 s.
4. Short: `yt_download()` → `ig_publish_video(..., "REELS")` → add returned ID to `ig_seen`.
5. Always: `yt_thumbnail()` → `make_story_video()` (ffmpeg, 1080×1920, 6 s) → `ig_publish_video(..., "STORIES")` → add ID to `ig_seen`.
6. `record()` writes success/failure to `history`.

### 3.2 Instagram → YouTube
1. `ig_recent_media()` lists the latest 15 media items.
2. For each ID not in `ig_seen`: add to `ig_seen`; skip if not a Reel video.
3. Download `media_url` → `yt_upload_short()` (Data API, resumable upload) → add returned ID to `yt_seen`.

### 3.3 Instagram publish sequence (`ig_publish_video`)
1. `POST /{ig-user-id}/media` with `upload_type=resumable` → container ID and upload URI.
2. `POST` raw bytes to the URI (`Authorization: OAuth <token>`, `offset`, `file_size`).
3. Poll `GET /{container-id}?fields=status_code` until `FINISHED` (max about 5 minutes).
4. `POST /{ig-user-id}/media_publish` with `creation_id` → published media ID.

## 4. Key design decisions
| Decision | Rationale |
|----------|-----------|
| GitHub Actions as the runner | Free, no always-on PC, no server to maintain. |
| State in a committed `state.json` | Survives between stateless runs; the dashboard reads it for free; no database. Hosts with ephemeral disks (e.g. free Render web services) would lose it and cause duplicates. |
| Mark items as seen *before* posting | Prefers a missed post over a duplicate post if a run fails halfway. |
| Store IDs the tool creates | Prevents A→B→A loops. |
| RSS for YouTube discovery | No API key or quota. |
| Resumable upload for Instagram | Avoids needing a public file host for videos. |
| Story built as a video from the thumbnail | Video upload is resumable and needs no public URL; images would need one. |
| Plain HTML dashboard | No build pipeline; deploys by enabling GitHub Pages. |
| First run only seeds | Avoids re-posting the back catalogue. |

## 5. Configuration
| Variable / secret | Purpose |
|-------------------|---------|
| `YT_CHANNEL_ID` | Channel to watch (not sensitive). |
| `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` | YouTube upload via OAuth. |
| `IG_ACCESS_TOKEN`, `IG_USER_ID` | Instagram Graph API (Page token, Business account ID). |
| `YT_COOKIES` (optional) | Cookies for yt-dlp if downloads are blocked on CI. |
| `YT_PRIVACY` | `public` / `unlisted` / `private` for uploaded Shorts. |
| `MAX_REEL_SECONDS` | Short/Reel length limit (default 90). |
| `DRY_RUN=1` | Log only, post nothing. |

## 6. Deployment
- **Back end:** push the repo to GitHub, add Secrets, enable Actions. The workflow runs on the schedule or via "Run workflow".
- **Front end:** enable GitHub Pages (branch `main`, root). The dashboard serves `index.html` and reads `state.json` from the same origin. A public repo is required for free Pages; it exposes only item IDs (secrets stay in GitHub Secrets).
- **Local:** `pip install -r requirements.txt`, set env vars, `python crosspost.py`; `python -m http.server` to preview the dashboard.

## 7. Failure modes
| Failure | Behaviour |
|---------|-----------|
| Posting error | Logged, recorded as `failed` in `history`, item stays marked seen (no retry). |
| No run for > 3 h | Dashboard shows "Check workflow". |
| Missing env vars | Script exits with a clear message. |
| Two runs at once | Prevented by workflow `concurrency`. |

## 8. Known limitations
- Failed items are not retried automatically (a manual repost or removing the ID from `state.json` is needed).
- Only the 15 most recent Instagram items and the RSS feed's latest videos are checked per run.
- Instagram resumable upload and yt-dlp on CI have not been tested against live accounts yet.

## 9. Future extensions
- Auto-cut Reel teasers from long videos.
- Retry queue for failed items.
- Per-platform caption templates.
- Additional platforms (TikTok, Facebook).
- Notification (email/Telegram) on failure.
