#!/usr/bin/env python3
"""Publish rendered ScriptWise Short/Reel to YouTube Shorts and Instagram Reels.

Environment variables (read from GitHub Secrets / environment, never hardcoded):
  - PUBLISH_MODE: "review" (default -> YT private) | "auto" (YT public + IG publish)
  - YOUTUBE_CLIENT_ID
  - YOUTUBE_CLIENT_SECRET
  - YOUTUBE_REFRESH_TOKEN
  - IG_USER_ID
  - IG_ACCESS_TOKEN
  - IG_PUBLISH_IN_REVIEW: optional "true" to also publish IG Reels when PUBLISH_MODE=review
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, TypeVar

import requests

IG_GRAPH_BASE = "https://graph.facebook.com/v22.0"
IG_RETRY_BACKOFFS = (15, 30)  # 3 total attempts with 15s / 30s backoff
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
T = TypeVar("T")


def sanitize_youtube_text(text: str, max_len: int) -> str:
    """Sanitize title/description for YouTube Data API v3 (rejects '<' and '>')."""
    cleaned = str(text or "")
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = cleaned.replace("->", "→").replace("<=", "≤").replace(">=", "≥")
    cleaned = cleaned.replace("<", "lt").replace(">", "gt")
    cleaned = _CONTROL_CHARS_RE.sub("", cleaned)
    cleaned = cleaned.strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip()
    return cleaned


def resolve_youtube_privacy(publish_mode: str) -> str:
    mode = (publish_mode or "review").strip().lower()
    if mode == "auto":
        return "public"
    if mode == "review":
        return "private"
    print(
        f"[PUBLISH] Unknown PUBLISH_MODE='{publish_mode}', defaulting YouTube privacy to 'private'.",
        file=sys.stderr,
    )
    return "private"


def retry_with_backoff(
    label: str,
    fn: Callable[[], T],
    backoffs: tuple[int, ...] = IG_RETRY_BACKOFFS,
) -> T:
    """Execute fn with up to len(backoffs)+1 attempts (15s/30s backoff for Instagram)."""
    attempts = len(backoffs) + 1
    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt < len(backoffs):
                delay = backoffs[attempt]
                print(
                    f"[{label}] Attempt {attempt + 1}/{attempts} failed: {exc}. "
                    f"Retrying in {delay}s...",
                    file=sys.stderr,
                    flush=True,
                )
                time.sleep(delay)
            else:
                print(
                    f"[{label}] Attempt {attempt + 1}/{attempts} failed permanently: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
    raise RuntimeError(f"{label} failed after {attempts} attempts: {last_exc}") from last_exc


def upload_youtube_short(
    video_path: Path,
    episode: dict[str, Any],
    publish_mode: str,
) -> dict[str, Any]:
    """Upload MP4 to YouTube Shorts via google-api-python-client (resumable=False)."""
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()

    if not all([client_id, client_secret, refresh_token]):
        raise RuntimeError(
            "Missing YouTube credentials (YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET / YOUTUBE_REFRESH_TOKEN)."
        )

    yt_meta = episode.get("youtube") or {}
    title = str(yt_meta.get("title") or episode.get("title") or "ScriptWise DSA Short")
    if "#shorts" not in title.lower():
        title = f"{title} #Shorts"
    title = sanitize_youtube_text(title, 100)

    description = str(yt_meta.get("description") or "")
    if "#shorts" not in description.lower():
        description = f"{description}\n\n#Shorts".strip()
    description = sanitize_youtube_text(description, 4900)

    tags = list(yt_meta.get("tags") or ["DSA", "Coding", "Shorts", "ScriptWise"])
    category_id = str(yt_meta.get("categoryId") or "27")
    privacy_status = resolve_youtube_privacy(publish_mode)

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": category_id,
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(
        str(video_path),
        mimetype="video/mp4",
        resumable=False,
    )

    print(
        f"[YOUTUBE] Uploading {video_path.name} (privacyStatus={privacy_status}, resumable=False)..."
    )
    response = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    ).execute()

    video_id = response.get("id")
    print(f"[YOUTUBE] Uploaded successfully: https://youtube.com/shorts/{video_id} ({privacy_status})")
    return response


def ensure_instagram_compliant_mp4(video_path: Path) -> Path:
    """Re-encode video to strict Instagram Reels specs (yuv420p TV bt709, GOP=60, AAC-LC 128k 48kHz, +faststart).

    Remotion renders JPEG frames by default, producing yuvj420p/bt470bg, ~317 kbps AAC,
    and ~8.3s keyframes — which triggers HTTP 400 ProcessingFailedError on rupload.facebook.com.
    """
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        print(
            "[INSTAGRAM] Warning: ffmpeg not found on PATH; uploading original MP4 as-is.",
            file=sys.stderr,
            flush=True,
        )
        return video_path

    out_path = video_path.with_name(f"{video_path.stem}_ig.mp4")
    cmd = [
        ffmpeg_bin,
        "-y",
        "-v",
        "error",
        "-i",
        str(video_path),
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-level:v",
        "4.0",
        "-pix_fmt",
        "yuv420p",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-color_range",
        "tv",
        "-vf",
        "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
        "-r",
        "30",
        "-g",
        "60",
        "-keyint_min",
        "60",
        "-sc_threshold",
        "0",
        "-crf",
        "23",
        "-maxrate",
        "4M",
        "-bufsize",
        "6M",
        "-c:a",
        "aac",
        "-profile:a",
        "aac_low",
        "-b:a",
        "128k",
        "-ar",
        "44100",
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    print(
        f"[INSTAGRAM] Normalizing {video_path.name} -> {out_path.name} "
        "(H.264 high yuv420p bt709 TV, GOP=60, AAC-LC 128k 44100Hz stereo, +faststart)...",
        flush=True,
    )
    subprocess.run(cmd, check=True)
    orig_mb = video_path.stat().st_size / (1024 * 1024)
    new_mb = out_path.stat().st_size / (1024 * 1024)
    print(
        f"[INSTAGRAM] Spec-compliant MP4 ready: {new_mb:.2f} MB (was {orig_mb:.2f} MB).",
        flush=True,
    )
    return out_path


def bake_cover_into_mp4(
    video_path: Path,
    cover_path: Path,
    frames: int = 3,
) -> Path:
    """Overlay cover.png cleanly onto the first N frames (default 3 = 0.10s @ 30fps).

    Uses -loop 1 + shortest=1 so every requested frame receives the cover PNG while
    preserving exact audio timing, duration, and every subsequent video frame.
    """
    if not cover_path.exists():
        print(f"[COVER] Warning: cover image not found at {cover_path}; skipping bake.", file=sys.stderr, flush=True)
        return video_path
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        print("[COVER] Warning: ffmpeg not found on PATH; skipping cover bake.", file=sys.stderr, flush=True)
        return video_path

    out_path = video_path.with_name(f"{video_path.stem}_final.mp4")
    cmd = [
        ffmpeg_bin,
        "-y",
        "-v",
        "error",
        "-i",
        str(video_path),
        "-loop",
        "1",
        "-i",
        str(cover_path),
        "-filter_complex",
        f"[1:v]scale=1080:1920,format=yuv420p[cov];[0:v][cov]overlay=0:0:enable='lt(n,{max(1, int(frames))})':shortest=1,format=yuv420p[v]",
        "-map",
        "[v]",
        "-map",
        "0:a?",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "20",
        "-c:a",
        "copy",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    print(
        f"[COVER] Baking {cover_path.name} into first {frames} frame(s) of {video_path.name} -> {out_path.name}...",
        flush=True,
    )
    subprocess.run(cmd, check=True)
    return out_path


def persist_publish_state(
    episode_path: Path,
    episode: dict[str, Any],
    drive_file_id: str | None = None,
) -> None:
    """Save updated episode JSON locally and back to Google Drive in-place (prevents duplicates)."""
    episode_path.write_text(
        json.dumps(episode, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    if drive_file_id and os.environ.get("GOOGLE_DRIVE_CREDENTIALS", "").strip():
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from gdrive_queue import update_drive_file_json

            update_drive_file_json(drive_file_id, episode_path)
        except Exception as exc:  # noqa: BLE001
            print(
                f"[PUBLISH] Warning: failed to persist publish state to Google Drive ({drive_file_id}): {exc}",
                file=sys.stderr,
                flush=True,
            )


def write_github_output(pairs: dict[str, str]) -> None:
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if not gh_out:
        return
    with open(gh_out, "a", encoding="utf-8") as fh:
        for key, value in pairs.items():
            fh.write(f"{key}={value}\n")


def _resolve_github_repo(gh_bin: str) -> str:
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if repo:
        return repo
    proc = subprocess.run(
        [gh_bin, "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"],
        check=True,
        capture_output=True,
        text=True,
    )
    repo = proc.stdout.strip()
    if not repo:
        raise RuntimeError("Could not determine GitHub repository (set GITHUB_REPOSITORY).")
    return repo


def _cleanup_temp_github_release(gh_bin: str, repo: str, tag_name: str) -> None:
    """Always delete temporary GitHub Release and its git tag without raising."""
    try:
        print(f"[INSTAGRAM] Cleaning up temporary GitHub release & tag '{tag_name}'...", flush=True)
        del_proc = subprocess.run(
            [
                gh_bin,
                "release",
                "delete",
                tag_name,
                "--repo",
                repo,
                "--cleanup-tag",
                "--yes",
            ],
            capture_output=True,
            text=True,
        )
        if del_proc.returncode == 0:
            print(f"[INSTAGRAM] Deleted temporary release & tag '{tag_name}'.", flush=True)
            return
        print(
            f"[INSTAGRAM] Warning: gh release delete returned {del_proc.returncode}: "
            f"{(del_proc.stderr or del_proc.stdout).strip()}",
            file=sys.stderr,
            flush=True,
        )
    except Exception as exc:  # noqa: BLE001
        print(
            f"[INSTAGRAM] Warning: failed to delete temporary release '{tag_name}': {exc}",
            file=sys.stderr,
            flush=True,
        )

    # Fallback: ensure git tag ref is removed even if release deletion failed/was partial
    try:
        tag_proc = subprocess.run(
            [gh_bin, "api", "-X", "DELETE", f"repos/{repo}/git/refs/tags/{tag_name}"],
            capture_output=True,
            text=True,
        )
        if tag_proc.returncode == 0:
            print(f"[INSTAGRAM] Deleted temporary tag ref '{tag_name}'.", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(
            f"[INSTAGRAM] Warning: fallback tag cleanup failed for '{tag_name}': {exc}",
            file=sys.stderr,
            flush=True,
        )


def _create_temp_github_release_assets(
    gh_bin: str,
    repo: str,
    tag_name: str,
    asset_paths: list[Path],
) -> dict[str, str]:
    """Upload assets to a temporary GitHub Release and return {filename: public HTTPS URL}."""
    names = ", ".join(p.name for p in asset_paths)
    print(
        f"[INSTAGRAM] Creating temporary GitHub release '{tag_name}' in {repo} "
        f"with asset(s) {names}...",
        flush=True,
    )
    create_proc = subprocess.run(
        [
            gh_bin,
            "release",
            "create",
            tag_name,
            *[str(p) for p in asset_paths],
            "--repo",
            repo,
            "--title",
            f"Temp IG upload {tag_name}",
            "--notes",
            "Temporary release asset(s) for Instagram Reels video_url/cover_url ingestion (auto-deleted).",
            "--latest=false",
        ],
        capture_output=True,
        text=True,
    )
    if create_proc.returncode != 0:
        raise RuntimeError(
            f"gh release create failed (exit {create_proc.returncode}): "
            f"{(create_proc.stderr or create_proc.stdout).strip()}"
        )

    view_proc = subprocess.run(
        [
            gh_bin,
            "release",
            "view",
            tag_name,
            "--repo",
            repo,
            "--json",
            "assets",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    release_data = json.loads(view_proc.stdout)
    assets = release_data.get("assets") or []
    url_map: dict[str, str] = {}
    for asset in assets:
        name = str(asset.get("name") or "")
        url = str(asset.get("url") or "")
        if name and url.startswith("https://"):
            url_map[name] = url

    for p in asset_paths:
        if p.name not in url_map:
            raise RuntimeError(f"Temporary release missing valid HTTPS URL for '{p.name}': {release_data}")
        try:
            head_resp = requests.head(url_map[p.name], allow_redirects=True, timeout=30)
            print(
                f"[INSTAGRAM] Verified public asset URL HTTP {head_resp.status_code}: {url_map[p.name]}",
                flush=True,
            )
        except Exception as exc:  # noqa: BLE001
            print(
                f"[INSTAGRAM] Warning: HEAD check on '{p.name}' failed ({exc}); proceeding.",
                file=sys.stderr,
                flush=True,
            )

    return url_map


def _create_temp_github_release_asset(
    gh_bin: str,
    repo: str,
    tag_name: str,
    asset_path: Path,
) -> str:
    """Backward-compatible single-asset wrapper around _create_temp_github_release_assets."""
    return _create_temp_github_release_assets(gh_bin, repo, tag_name, [asset_path])[asset_path.name]


MAX_IG_HASHTAGS = 5
_IG_HASHTAG_RE = re.compile(r"(?<![\w/])#([A-Za-z0-9_]+)")


def count_instagram_hashtags(caption: str) -> int:
    """Count hashtags in an Instagram caption (ignoring URL fragments like example.com#frag)."""
    return len(_IG_HASHTAG_RE.findall(caption or ""))


def cap_instagram_hashtags(caption: str, max_hashtags: int = MAX_IG_HASHTAGS) -> tuple[str, int, int]:
    """Enforce Instagram's max hashtag cap (5) while preserving order and deduplicating case-insensitively.

    Returns (cleaned_caption, original_count, kept_count).
    """
    text = str(caption or "")
    matches = list(_IG_HASHTAG_RE.finditer(text))
    orig_count = len(matches)
    if orig_count <= max_hashtags:
        seen_check = {m.group(1).lower() for m in matches}
        if len(seen_check) == orig_count:
            return text.strip(), orig_count, orig_count

    seen: set[str] = set()
    kept = 0

    def _replace(m: re.Match[str]) -> str:
        nonlocal kept
        key = m.group(1).lower()
        if key in seen or kept >= max_hashtags:
            return ""
        seen.add(key)
        kept += 1
        return m.group(0)

    cleaned = _IG_HASHTAG_RE.sub(_replace, text)
    # Tidy leftover horizontal spaces and empty lines created by stripped hashtags
    lines = [re.sub(r"[ \t]{2,}", " ", ln).rstrip() for ln in cleaned.splitlines()]
    # Remove trailing empty lines and collapse 3+ consecutive blank lines
    out_lines: list[str] = []
    blank_run = 0
    for ln in lines:
        if ln.strip() == "":
            blank_run += 1
            if blank_run <= 1 and out_lines:
                out_lines.append("")
        else:
            blank_run = 0
            out_lines.append(ln.strip() if ln.startswith(" ") and not ln.strip().startswith("#") else ln)
    while out_lines and out_lines[-1] == "":
        out_lines.pop()
    return "\n".join(out_lines).strip(), orig_count, kept


def upload_instagram_reel(
    video_path: Path,
    episode: dict[str, Any],
    cover_path: Path | None = None,
) -> dict[str, Any]:
    """Publish Reel via Instagram Graph API v22.0 video_url using a temporary GitHub Release asset.

    Always sets thumb_offset=0 AND attaches cover_url when cover_path exists so
    Instagram's 4:5 profile grid always shows the bright high-contrast cover.
    """
    ig_user_id = os.environ.get("IG_USER_ID", "").strip()
    ig_access_token = os.environ.get("IG_ACCESS_TOKEN", "").strip()

    if not ig_user_id or not ig_access_token:
        raise RuntimeError("Missing Instagram credentials (IG_USER_ID / IG_ACCESS_TOKEN).")

    gh_bin = shutil.which("gh")
    if not gh_bin:
        raise RuntimeError("GitHub CLI ('gh') not found on PATH; required for temporary release upload.")

    repo = _resolve_github_repo(gh_bin)
    ig_video_path = ensure_instagram_compliant_mp4(video_path)
    ig_meta = episode.get("instagram") or {}
    raw_caption = str(
        ig_meta.get("caption")
        or episode.get("caption")
        or episode.get("title")
        or "ScriptWise DSA"
    )
    caption, orig_tags, kept_tags = cap_instagram_hashtags(raw_caption, max_hashtags=MAX_IG_HASHTAGS)
    if orig_tags > kept_tags:
        print(
            f"[INSTAGRAM] Trimmed caption hashtags {orig_tags} -> {kept_tags} (max {MAX_IG_HASHTAGS} cap).",
            flush=True,
        )

    run_id = os.environ.get("GITHUB_RUN_ID", "").strip() or str(int(time.time()))
    safe_ep_id = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(episode.get("id") or "episode")).strip("-") or "episode"
    tag_name = f"tmp-ig-{run_id}-{safe_ep_id}"

    upload_assets = [ig_video_path]
    has_cover = bool(cover_path and cover_path.exists())
    if has_cover and cover_path is not None:
        upload_assets.append(cover_path)

    try:
        url_map = _create_temp_github_release_assets(gh_bin, repo, tag_name, upload_assets)
        video_url = url_map[ig_video_path.name]
        cover_url = url_map[cover_path.name] if (has_cover and cover_path is not None) else None

        # Step 1: Create REELS container using public video_url + cover_url / thumb_offset=0
        def _create_container() -> dict[str, Any]:
            create_url = f"{IG_GRAPH_BASE}/{ig_user_id}/media"
            print(
                f"[INSTAGRAM] Creating REELS container via video_url at {create_url} "
                f"(thumb_offset=0, cover_url={'yes' if cover_url else 'no'})...",
                flush=True,
            )
            payload: dict[str, str] = {
                "media_type": "REELS",
                "video_url": video_url,
                "caption": caption,
                "share_to_feed": "true",
                "thumb_offset": "0",
                "access_token": ig_access_token,
            }
            if cover_url:
                payload["cover_url"] = cover_url
            resp = requests.post(
                create_url,
                data=payload,
                timeout=60,
            )
            print(
                f"[INSTAGRAM] Container create HTTP {resp.status_code} | body: {resp.text}",
                flush=True,
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"Container creation failed (HTTP {resp.status_code}): {resp.text}")
            data = resp.json()
            if not data.get("id"):
                raise RuntimeError(f"Container response missing 'id': {data}")
            return data

        container = retry_with_backoff("INSTAGRAM-CREATE-VIDEO-URL", _create_container)
        creation_id = str(container["id"])

        # Step 2: Poll processing status every 10s up to 3 minutes (18 polls)
        max_polls = 18
        for poll_idx in range(1, max_polls + 1):
            def _check_status() -> dict[str, Any]:
                resp = requests.get(
                    f"{IG_GRAPH_BASE}/{creation_id}",
                    params={
                        "fields": "status_code,status",
                        "access_token": ig_access_token,
                    },
                    timeout=30,
                )
                print(
                    f"[INSTAGRAM] Status poll ({poll_idx}/{max_polls}) HTTP {resp.status_code} | body: {resp.text}",
                    flush=True,
                )
                if resp.status_code >= 400:
                    raise RuntimeError(f"Status poll failed (HTTP {resp.status_code}): {resp.text}")
                return resp.json()

            status_data = retry_with_backoff("INSTAGRAM-STATUS", _check_status)
            status_code = str(status_data.get("status_code") or "").upper()
            if status_code == "FINISHED":
                break
            if status_code in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Instagram processing failed: {status_data}")
            if poll_idx < max_polls:
                time.sleep(10)
        else:
            raise RuntimeError(
                f"Instagram media container {creation_id} timed out after 3 minutes waiting for FINISHED."
            )

        # Step 3: Publish the Reel
        def _publish_media() -> dict[str, Any]:
            resp = requests.post(
                f"{IG_GRAPH_BASE}/{ig_user_id}/media_publish",
                data={
                    "creation_id": creation_id,
                    "access_token": ig_access_token,
                },
                timeout=60,
            )
            print(
                f"[INSTAGRAM] media_publish HTTP {resp.status_code} | body: {resp.text}",
                flush=True,
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"media_publish failed (HTTP {resp.status_code}): {resp.text}")
            return resp.json()

        print(f"[INSTAGRAM] Publishing Reel container {creation_id}...", flush=True)
        published = retry_with_backoff("INSTAGRAM-PUBLISH", _publish_media)
        print(f"[INSTAGRAM] Published successfully: media_id={published.get('id')}", flush=True)
        return published
    finally:
        _cleanup_temp_github_release(gh_bin, repo, tag_name)


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish ScriptWise Short to YouTube Shorts & Instagram Reels.")
    parser.add_argument("--episode", required=True, help="Path to episode JSON file")
    parser.add_argument("--video", required=True, help="Path to rendered MP4 file")
    parser.add_argument("--cover", default="", help="Optional CoverCard PNG path (e.g. out/cover.png) for IG cover_url")
    parser.add_argument("--bake-cover", action="store_true", help="Overlay --cover onto first 2 frames of --video before upload")
    parser.add_argument("--drive-file-id", default="", help="Optional Google Drive file ID to persist publish state")
    parser.add_argument("--skip-youtube", action="store_true", help="Skip YouTube upload")
    parser.add_argument("--skip-instagram", action="store_true", help="Skip Instagram upload")
    parser.add_argument("--force-ig", action="store_true", help="Upload to Instagram even in review mode")
    parser.add_argument("--dry-run", action="store_true", help="Validate metadata and env without uploading")
    args = parser.parse_args()

    episode_path = Path(args.episode)
    video_path = Path(args.video)
    cover_path = Path(args.cover) if args.cover.strip() else None
    if not episode_path.exists():
        print(f"ERROR: Episode JSON not found: {episode_path}", file=sys.stderr)
        return 1
    if not args.dry_run and not video_path.exists():
        print(f"ERROR: Video file not found: {video_path}", file=sys.stderr)
        return 1

    episode = json.loads(episode_path.read_text(encoding="utf-8"))
    publish_mode = os.environ.get("PUBLISH_MODE", "review").strip().lower()
    yt_privacy = resolve_youtube_privacy(publish_mode)
    ig_in_review = args.force_ig or os.environ.get("IG_PUBLISH_IN_REVIEW", "").strip().lower() == "true"
    drive_file_id = args.drive_file_id.strip() or None

    yt_meta = episode.get("youtube") or {}
    yt_already_published = bool(yt_meta.get("published")) or episode.get("id") == "day01_two_pointers"
    yt_video_id = yt_meta.get("videoId") or ("Md-d-wzvvAo" if episode.get("id") == "day01_two_pointers" else None)

    ig_meta = episode.get("instagram") or {}
    ig_already_published = bool(ig_meta.get("published"))
    ig_media_id = ig_meta.get("mediaId")

    print(
        f"[PUBLISH] Episode={episode.get('id')} | PUBLISH_MODE={publish_mode} | "
        f"YouTube privacy={yt_privacy}",
        flush=True,
    )

    if args.dry_run:
        if yt_already_published:
            print(
                f"[YOUTUBE] Would skip re-upload for already-published episode "
                f"'{episode.get('id')}' (videoId={yt_video_id}).",
                flush=True,
            )
        if ig_already_published:
            print(
                f"[INSTAGRAM] Would skip re-upload for already-published episode "
                f"'{episode.get('id')}' (mediaId={ig_media_id}).",
                flush=True,
            )
        print("[PUBLISH] Dry-run complete. No network calls made.", flush=True)
        return 0

    errors: list[str] = []
    youtube_done = False
    instagram_done = False

    # YouTube Shorts
    if args.skip_youtube:
        print("[YOUTUBE] Skipped via flag.", flush=True)
    elif yt_already_published:
        youtube_done = True
        print(
            f"[YOUTUBE] Episode '{episode.get('id')}' is already published "
            f"(videoId={yt_video_id}); skipping re-upload.",
            flush=True,
        )
    elif not all(
        os.environ.get(k, "").strip()
        for k in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")
    ):
        print("[YOUTUBE] Credentials not configured; skipping YouTube upload.", flush=True)
    else:
        try:
            yt_resp = upload_youtube_short(video_path, episode, publish_mode)
            youtube_done = True
            yt_state = dict(episode.get("youtube") or {})
            yt_state["published"] = True
            yt_state["videoId"] = yt_resp.get("id")
            episode["youtube"] = yt_state
            # Persist immediately so a subsequent IG failure NEVER causes a YT duplicate on retry.
            persist_publish_state(episode_path, episode, drive_file_id)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"YouTube: {exc}")
            print(f"[YOUTUBE] ERROR: {exc}", file=sys.stderr, flush=True)

    if not args.dry_run and args.bake_cover and cover_path and cover_path.exists():
        video_path = bake_cover_into_mp4(video_path, cover_path, frames=3)

    # Instagram Reels
    if args.skip_instagram:
        print("[INSTAGRAM] Skipped via flag.", flush=True)
    elif ig_already_published:
        instagram_done = True
        print(
            f"[INSTAGRAM] Episode '{episode.get('id')}' is already published "
            f"(mediaId={ig_media_id}); skipping re-upload.",
            flush=True,
        )
    elif publish_mode != "auto" and not ig_in_review:
        print(
            "[INSTAGRAM] Skipping public Reel upload while PUBLISH_MODE='review'. "
            "Set PUBLISH_MODE=auto (or IG_PUBLISH_IN_REVIEW=true) to publish.",
            flush=True,
        )
    elif not all(os.environ.get(k, "").strip() for k in ("IG_USER_ID", "IG_ACCESS_TOKEN")):
        print("[INSTAGRAM] Credentials not configured; skipping Instagram upload.", flush=True)
    else:
        try:
            ig_resp = upload_instagram_reel(video_path, episode, cover_path=cover_path)
            instagram_done = True
            ig_state = dict(episode.get("instagram") or {})
            ig_state["published"] = True
            ig_state["mediaId"] = ig_resp.get("id")
            episode["instagram"] = ig_state
            persist_publish_state(episode_path, episode, drive_file_id)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"Instagram: {exc}")
            print(f"[INSTAGRAM] ERROR: {exc}", file=sys.stderr, flush=True)

    write_github_output(
        {
            "youtube_done": "true" if youtube_done else "false",
            "instagram_done": "true" if instagram_done else "false",
        }
    )

    if errors:
        print(f"[PUBLISH] Finished with errors: {'; '.join(errors)}", file=sys.stderr, flush=True)
        return 1

    print("[PUBLISH] Done.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
