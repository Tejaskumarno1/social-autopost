# Product Requirements Document: Autopost

Version 0.1 · Status: draft, implementation started (code not yet tested against live accounts)

## 1. Summary
A free, open-source, hands-off tool that mirrors content between a creator's YouTube channel and Instagram account, and announces new YouTube videos with an Instagram Story.

## 2. Problem
Posting the same content on several platforms by hand is repetitive and easy to forget. Paid tools (Buffer, Hootsuite, Zapier) cost money and add platform limits. The creator wants it to run on its own, at no cost, without a PC left switched on.

## 3. Users
- **Primary:** a solo creator with one YouTube channel and one Instagram Professional account.
- **Skill level:** non-coder. Setup is a one-time guided task (accounts, keys); day-to-day use is zero-touch.

## 4. Goals
| # | Goal |
|---|------|
| G1 | New YouTube Short (vertical, ≤ 90 s) automatically becomes an Instagram Reel. |
| G2 | Every new YouTube video (short or long) automatically triggers an Instagram Story announcing it. |
| G3 | New Instagram Reel automatically becomes a YouTube Short. |
| G4 | Nothing is ever posted twice, and the two directions never loop. |
| G5 | Runs unattended with no paid hosting and no always-on PC. |
| G6 | A dashboard shows status and recent activity. |

## 5. Non-goals (v1)
- Personal Instagram accounts (the Graph API does not support publishing for them).
- Long-form YouTube videos posted as full Instagram videos (only a Story announcement).
- Link stickers, music, polls or other interactive Story elements (not available through the API).
- Instagram feed photos/carousels, TikTok, Facebook, X and other platforms.
- Editing captions with AI, analytics, multi-account support.
- Back-filling old content (the first run only records what already exists).

## 6. Functional requirements
| ID | Requirement |
|----|-------------|
| F1 | Poll the YouTube channel RSS feed for new videos on a schedule (every 15 minutes). |
| F2 | Classify a video as a Short when it is vertical and ≤ `MAX_REEL_SECONDS` (default 90). |
| F3 | For a Short: download it and publish an Instagram Reel with the title as caption. |
| F4 | For every new video: generate a 1080×1920 Story video from the thumbnail (blurred background) and publish it. |
| F5 | Poll Instagram media for new Reels; for each, download and upload to YouTube as a Short (`#Shorts` title/description). |
| F6 | Persist handled item IDs in `state.json`; mark items before posting so a failure never causes a duplicate. |
| F7 | Record IDs of items the tool itself created so they are not mirrored back (loop prevention). |
| F8 | First run records existing items and posts nothing. |
| F9 | Support `DRY_RUN=1` to log intended actions without posting. |
| F10 | Keep the last 50 activity entries (time, direction, type, title, result, error) in `state.json`. |
| F11 | Dashboard shows status, last run, tracked item counts, recent activity, and a "Run now" link. |
| F12 | Secrets are supplied only through GitHub Secrets or environment variables, never stored in the repo. |

## 7. Non-functional requirements
- **Cost:** £0/$0 on free tiers (GitHub Actions, GitHub Pages, YouTube Data API quota, Meta Graph API).
- **Reliability:** a failure on one item must not stop the others; failures are visible on the dashboard.
- **Security:** least-privilege scopes (`youtube.upload`; Instagram content-publish); tokens never logged.
- **Maintainability:** single Python file for logic, plain HTML for the dashboard, no build step.

## 8. External constraints and risks
| Risk | Impact | Mitigation |
|------|--------|------------|
| Google API audit required before uploads can be public | Shorts upload as private until approved | Start the audit request early; `YT_PRIVACY` setting; uploads usable as private meanwhile. |
| YouTube bot-blocking on GitHub runner IPs (yt-dlp downloads) | Shorts → Reel may fail | Optional `YT_COOKIES` secret; fallback is running the script on a home PC (Task Scheduler). |
| Instagram resumable upload behaviour is untested here | Reel/Story posting may need adjustment | Test with `DRY_RUN`, then one real post; fix against real API responses. |
| Meta token expiry | Posting stops | Use a Page access token derived from a long-lived user token (does not expire); dashboard "Check workflow" status when no run for 3 h. |
| GitHub disables scheduled workflows after 60 days of repo inactivity | Silent stop | Check occasionally; state commits and manual runs reactivate it. |
| YouTube quota (10,000 units/day, upload ≈ 1,600) | ~6 uploads/day | Sufficient for normal use. |
| Re-uploading Instagram media with licensed music | May be muted/claimed on YouTube | Documented limitation. |

## 9. Success metrics
- A new Short on either platform appears on the other within ~20 minutes with no manual step.
- Zero duplicate posts over 30 days.
- The workflow's last run is under 3 hours old on the dashboard.

## 10. Milestones
1. **M0:** Code scaffold, state tracking, workflow, dashboard, docs (done in draft).
2. **M1:** Accounts and keys set up (Instagram Professional, Meta app, Google Cloud project, GitHub repo + Secrets).
3. **M2:** First run (seed) + `DRY_RUN` verification.
4. **M3:** First real YouTube → Instagram Story and Reel, then Instagram → YouTube Short.
5. **M4:** Google audit approved, privacy set to `public`, dashboard deployed on GitHub Pages.

## 11. Open questions
- Should long videos also get a Reel teaser clip (auto-cut)? (v2)
- Should Story text/branding be customisable?
- Should captions be adapted per platform (hashtags, links)?
