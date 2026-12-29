# scriptwise-dsa-engine

Automated **Remotion + GitHub Actions** vertical video factory (`1080×1920 @ 30fps`) for **@stackbyankaj • ScriptWise** YouTube Shorts and Instagram Reels.

## What's Inside

- **Remotion Motion Engine (`src/`)** — `Inter` + `JetBrains Mono`, strictly locked inside mobile safe zones (`top: 160px`, `bottom: 220px`, `left/right: 64px`), driven by `public/timeline.json` for zero audio/visual sync drift.
  - `ArrayStrip`: numbered boxes with `yellow` (checking), `red` (discard), and `green` (match) states
  - `Pointer`: spring-gliding arrows (`L`, `R`, `slow`, `fast`) aligned to exact array indices
  - `ComplexityRace`: animated bar race (e.g. `O(n²)` vs `O(n)`)
  - `CodeSync`: dark terminal Python code block highlighting active lines per step
  - `ScriptWiseOutro`: `"@stackbyankaj • ScriptWise"` card + DM Share Sheet with initial circles (`Krishna`, `Hritik Suman` selected, `Shreyashri`, `Star lit`, `Deeptirtha`, `Ajay Bhatia`)
- **Audio & Auto-Sync (`scripts/generate_audio_and_sync.py`)** — 50/50 Hinglish TTS via Gemini 2.5 Flash TTS (voice `Rasalgethi`, natural `atempo=1.0`) with `429` retry backoff, WAV duration & pause detection via `wave`/`numpy`, and subtle UI SFX strictly **after 3.5 seconds**. Outputs `public/vo.wav`, `public/sfx.wav`, and `public/timeline.json`.
- **Publishing (`scripts/publish.py`)** — YouTube Shorts upload (`resumable=False`, `privacyStatus` driven by `PUBLISH_MODE`) and Instagram Reels upload via `video_url` (temporary GitHub Release asset, `graph.facebook.com/v22.0`, auto-deleted in `finally`). Saves publish state back to Google Drive to prevent duplicates.
- **Google Drive Queue (`scripts/gdrive_queue.py`)** — polls `ScriptWise_Queue` (`1kArqw8wLCbyF4wR3iYVD8qZiHdvw3lrm`) and moves finished JSONs to `ScriptWise_Done` (`1E4sHOMi3YuEFqJnLxJYQNYajAG9g359E`).
- **Workflow (`.github/workflows/scriptwise_pipeline.yml`)** — runs on `workflow_dispatch`, push to `queue/*.json`, and 3× daily via cron (**11:00 AM, 2:00 PM, and 9:00 PM IST** / `05:30`, `08:30`, `15:30 UTC`). Always saves the rendered MP4 as a GitHub Artifact backup.

## GitHub Secrets Checklist

Add these under **Settings → Secrets and variables → Actions → Secrets**:

- [ ] `GEMINI_API_KEY` — Gemini API key for `gemini-2.5-flash-preview-tts` (`Rasalgethi` voice)
- [ ] `YOUTUBE_CLIENT_ID` — Google OAuth 2.0 client ID for YouTube Data API v3
- [ ] `YOUTUBE_CLIENT_SECRET` — Google OAuth 2.0 client secret
- [ ] `YOUTUBE_REFRESH_TOKEN` — Refresh token with `https://www.googleapis.com/auth/youtube.upload` scope
- [ ] `IG_USER_ID` — Instagram Graph API Business/Creator account ID
- [ ] `IG_ACCESS_TOKEN` — Long-lived Meta access token with Reels publishing permissions
- [ ] `GOOGLE_DRIVE_CREDENTIALS` — *(Optional)* Service account JSON string with access to `ScriptWise_Queue` and `ScriptWise_Done`

### Optional Repository Variable

Under **Settings → Secrets and variables → Actions → Variables**:

- [ ] `PUBLISH_MODE` — Defaults to `review` (`private` on YouTube, skips public IG upload). Set to `auto` to upload YouTube Shorts as `public` and publish Instagram Reels automatically.

> Optional safety override: set `IG_PUBLISH_IN_REVIEW=true` only if you want Instagram Reels published while `PUBLISH_MODE=review`.

## Local Preview

```bash
npm install
pip install -r requirements.txt

# Preview timing & SFX without calling Gemini API
python3 scripts/generate_audio_and_sync.py --episode queue/day01_two_pointers.json --output-dir public --dry-run

# Or generate real Hinglish voiceover with Gemini TTS
export GEMINI_API_KEY=your_key_here
python3 scripts/generate_audio_and_sync.py --episode queue/day01_two_pointers.json --output-dir public

# Launch Remotion Studio or render MP4
npm run studio
npm run render
```