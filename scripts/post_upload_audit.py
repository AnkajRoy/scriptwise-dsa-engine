#!/usr/bin/env python3
"""Post-upload QA audit agent for ScriptWise Shorts & Reels.

Audits the rendered MP4, public/vo.wav, public/sfx.wav, and public/timeline.json across:
- Audio-visual sync (faster-whisper word alignment on muxed MP4 audio)
- Audio quality (LUFS, true peak dBTP clipping, mid-speech dead air, zero SFX in first 3.5s)
- Visual quality (1080x1920 @ 30fps H.264 yuv420p, blank/solid frames, >2.5s frozen frames,
  and scene-transition pixel change)
- Compliance (banned slang, forbidden '->' in metadata, complexity.bars schema, stale labels)

Emits a structured JSON feedback report, uploads it as
feedback_<episode>_<YYYY-MM-DD>.json to DRIVE_FEEDBACK_FOLDER_ID, and prunes
feedback reports older than 30 days.
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import generate_audio_and_sync as gas  # noqa: E402
import validate_episode as ve  # noqa: E402

DEFAULT_FEEDBACK_FOLDER_ID = "12YKB_zl1iy41wm_WGFmvK5RkFRZrc9JW"
RETENTION_DAYS = 30

# Sync & pacing thresholds
SYNC_WARN_TOLERANCE_SEC = 0.15
SYNC_CRITICAL_TOLERANCE_SEC = 0.25
MAX_OUTRO_AUDIT_SEC = 6.5
MIN_OUTRO_AUDIT_SEC = 1.5

# Audio quality thresholds
MIN_INTEGRATED_LUFS = -16.0
MAX_INTEGRATED_LUFS = -12.0
MAX_TRUE_PEAK_DBTP = -1.0
MAX_MID_SPEECH_SILENCE_SEC = 1.8
SFX_SILENT_HEAD_SEC = 3.5

# Visual quality thresholds
EXPECTED_WIDTH = 1080
EXPECTED_HEIGHT = 1920
EXPECTED_FPS = 30.0
BLANK_FRAME_STD_THRESHOLD = 4.0
FROZEN_DIFF_THRESHOLD = 0.08
FROZEN_MAX_SEC = 2.5
TRANSITION_MIN_DIFF = 1.5
FRAME0_MIN_LUMA = 18.0
FRAME0_MIN_CONTRAST_STD = 14.0
COVER_FRAME0_MAX_DIFF = 22.0

# Banned slang patterns (word-boundary matched to avoid false positives like 'your')
BANNED_SLANG_PATTERNS = (
    r"\byo\b",
    r"\bbro\b",
    r"\bbruh\b",
    r"\bbhai\s+log\b",
    r"\bguys\b",
    r"\byaar\b",
    r"\bdoston\b",
    r"\blmaf\b",
    r"\bcringe\b",
    r"\bnoob\b",
    r"\bfam\b",
)

STALE_LABELS = ("SORTED ARRAY", "TARGET SUM")

# Reusable regexes for ffmpeg audio diagnostics
_EBUR128_I_RE = re.compile(r"Summary:.*?I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", re.DOTALL)
_EBUR128_I_FALLBACK_RE = re.compile(r"\bI:\s*(-?\d+(?:\.\d+)?)\s*LUFS")
_EBUR128_TP_RE = re.compile(r"Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS")
_VOL_MAX_RE = re.compile(r"max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB")
_VOL_MEAN_RE = re.compile(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB")
_SIL_START_RE = re.compile(r"silence_start:\s*([0-9]+(?:\.[0-9]+)?)")
_SIL_END_RE = re.compile(
    r"silence_end:\s*([0-9]+(?:\.[0-9]+)?)\s*\|\s*silence_duration:\s*([0-9]+(?:\.[0-9]+)?)"
)
_FEEDBACK_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})\.json$", re.IGNORECASE)


def _issue(
    severity: str,
    component: str,
    timestamp_sec: float | None,
    message: str,
    auto_rule: str,
) -> dict[str, Any]:
    return {
        "severity": severity,  # "critical" | "warning" | "info"
        "component": component,
        "timestamp_sec": round(float(timestamp_sec), 3) if timestamp_sec is not None else None,
        "message": message,
        "auto_rule": auto_rule,
    }


def parse_ebur128_metrics(stderr: str) -> dict[str, float | None]:
    """Parse integrated LUFS and true peak (dBTP/dBFS) from ffmpeg ebur128 output."""
    text = stderr or ""
    lufs: float | None = None
    m_sum = _EBUR128_I_RE.search(text)
    if m_sum:
        lufs = float(m_sum.group(1))
    else:
        all_i = _EBUR128_I_FALLBACK_RE.findall(text)
        if all_i:
            lufs = float(all_i[-1])

    tp_match = _EBUR128_TP_RE.findall(text)
    true_peak = float(tp_match[-1]) if tp_match else None
    return {"integrated_lufs": lufs, "true_peak_dbtp": true_peak}


def parse_volumedetect_metrics(stderr: str) -> dict[str, float | None]:
    """Parse mean_volume and max_volume (dB) from ffmpeg volumedetect output."""
    text = stderr or ""
    m_max = _VOL_MAX_RE.search(text)
    m_mean = _VOL_MEAN_RE.search(text)
    return {
        "max_volume_db": float(m_max.group(1)) if m_max else None,
        "mean_volume_db": float(m_mean.group(1)) if m_mean else None,
    }


def parse_mid_speech_silences(
    stderr: str,
    total_duration: float,
    min_gap_sec: float = MAX_MID_SPEECH_SILENCE_SEC,
    edge_guard_sec: float = 0.5,
) -> list[dict[str, float]]:
    """Return unexpected mid-speech silence gaps exceeding min_gap_sec."""
    gaps: list[dict[str, float]] = []
    cur_start: float | None = None
    for line in (stderr or "").splitlines():
        ms = _SIL_START_RE.search(line)
        if ms:
            cur_start = float(ms.group(1))
            continue
        me = _SIL_END_RE.search(line)
        if me:
            end_t = float(me.group(1))
            dur_t = float(me.group(2))
            start_t = cur_start if cur_start is not None else max(0.0, end_t - dur_t)
            cur_start = None
            if start_t <= edge_guard_sec or end_t >= max(edge_guard_sec, total_duration - edge_guard_sec):
                continue
            if dur_t > min_gap_sec:
                gaps.append(
                    {
                        "start_sec": round(start_t, 3),
                        "end_sec": round(end_t, 3),
                        "duration_sec": round(dur_t, 3),
                    }
                )
    return gaps


def _parse_fps(rate_str: str) -> float:
    raw = (rate_str or "").strip()
    if "/" in raw:
        num, den = raw.split("/", 1)
        try:
            d = float(den)
            return float(num) / d if d != 0 else 0.0
        except ValueError:
            return 0.0
    try:
        return float(raw)
    except ValueError:
        return 0.0


def probe_video_specs(video_path: Path) -> dict[str, Any]:
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        raise RuntimeError("ffprobe not found on PATH")
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_streams",
        "-show_format",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    info = json.loads(proc.stdout or "{}")
    v_stream = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    a_stream = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), {})
    fmt = info.get("format") or {}
    return {
        "width": int(v_stream.get("width") or 0),
        "height": int(v_stream.get("height") or 0),
        "fps": round(_parse_fps(str(v_stream.get("r_frame_rate") or v_stream.get("avg_frame_rate") or "0")), 3),
        "video_codec": str(v_stream.get("codec_name") or ""),
        "pix_fmt": str(v_stream.get("pix_fmt") or ""),
        "audio_codec": str(a_stream.get("codec_name") or ""),
        "audio_sample_rate": int(a_stream.get("sample_rate") or 0),
        "duration_sec": round(float(fmt.get("duration") or v_stream.get("duration") or 0.0), 4),
        "size_bytes": int(fmt.get("size") or video_path.stat().st_size),
    }


def check_sfx_first_3_5s(sfx_path: Path | None, guard_sec: float = SFX_SILENT_HEAD_SEC) -> dict[str, Any]:
    if not sfx_path or not sfx_path.exists():
        return {"checked": False, "peak_head": 0.0, "passed": True}
    samples, sr = gas.load_wav_samples(sfx_path)
    head_n = min(len(samples), int(math.ceil(guard_sec * sr)))
    peak_head = float(np.max(np.abs(samples[:head_n]))) if head_n > 0 else 0.0
    return {
        "checked": True,
        "peak_head": round(peak_head, 6),
        "passed": peak_head <= 1e-5,
    }


def analyze_audio_quality(
    video_path: Path,
    sfx_path: Path | None,
    duration_sec: float,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    issues: list[dict[str, Any]] = []
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return {"error": "ffmpeg unavailable"}, [
            _issue("critical", "audio", None, "ffmpeg not found on PATH", "ffmpeg_missing")
        ]

    # ebur128 loudness & true peak
    ebur_proc = subprocess.run(
        [
            ffmpeg_bin,
            "-hide_banner",
            "-nostats",
            "-i",
            str(video_path),
            "-af",
            "ebur128=peak=true",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    ebur = parse_ebur128_metrics(ebur_proc.stderr)

    # volumedetect fallback/supplement
    vol_proc = subprocess.run(
        [
            ffmpeg_bin,
            "-hide_banner",
            "-nostats",
            "-i",
            str(video_path),
            "-af",
            "volumedetect",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    vol = parse_volumedetect_metrics(vol_proc.stderr)

    # silencedetect for unexpected mid-speech dead air (> 1.8s)
    sil_proc = subprocess.run(
        [
            ffmpeg_bin,
            "-hide_banner",
            "-nostats",
            "-i",
            str(video_path),
            "-af",
            f"silencedetect=noise=-40dB:d={MAX_MID_SPEECH_SILENCE_SEC:.1f}",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    dead_air = parse_mid_speech_silences(sil_proc.stderr, duration_sec)

    lufs = ebur["integrated_lufs"]
    true_peak = ebur["true_peak_dbtp"] if ebur["true_peak_dbtp"] is not None else vol["max_volume_db"]

    if lufs is not None and (lufs < MIN_INTEGRATED_LUFS or lufs > MAX_INTEGRATED_LUFS):
        issues.append(
            _issue(
                "warning",
                "audio",
                None,
                f"Integrated loudness {lufs:.1f} LUFS outside target range [{MIN_INTEGRATED_LUFS}, {MAX_INTEGRATED_LUFS}] LUFS",
                "lufs_out_of_range",
            )
        )
    if true_peak is not None and true_peak > MAX_TRUE_PEAK_DBTP:
        issues.append(
            _issue(
                "critical",
                "audio",
                None,
                f"True peak {true_peak:.2f} dBTP exceeds safe ceiling {MAX_TRUE_PEAK_DBTP:.1f} dBTP (clipping risk)",
                "audio_clipping",
            )
        )
    for gap in dead_air:
        issues.append(
            _issue(
                "warning",
                "audio",
                gap["start_sec"],
                f"Unexpected mid-speech dead air of {gap['duration_sec']:.2f}s at {gap['start_sec']:.2f}s",
                "mid_speech_dead_air",
            )
        )

    sfx_head = check_sfx_first_3_5s(sfx_path)
    if sfx_head["checked"] and not sfx_head["passed"]:
        issues.append(
            _issue(
                "critical",
                "sfx",
                0.0,
                f"Non-zero SFX energy detected in first {SFX_SILENT_HEAD_SEC}s (peak={sfx_head['peak_head']:.5f})",
                "sfx_before_3_5s",
            )
        )

    metrics = {
        "integrated_lufs": lufs,
        "true_peak_dbtp": true_peak,
        "mean_volume_db": vol["mean_volume_db"],
        "max_volume_db": vol["max_volume_db"],
        "mid_speech_dead_air": dead_air,
        "sfx_head_peak": sfx_head["peak_head"],
        "sfx_head_checked": sfx_head["checked"],
    }
    return metrics, issues


def extract_downscaled_frames(
    video_path: Path,
    sample_fps: float = 2.0,
    width: int = 108,
    height: int = 192,
) -> list[np.ndarray]:
    """Decode video frames at sample_fps into RGB24 uint8 numpy arrays (fast, no OpenCV needed)."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return []
    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-v",
        "error",
        "-i",
        str(video_path),
        "-vf",
        f"fps={sample_fps},scale={width}:{height}",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    frame_bytes = width * height * 3
    if proc.returncode != 0 or len(proc.stdout) < frame_bytes:
        return []
    n_frames = len(proc.stdout) // frame_bytes
    raw = np.frombuffer(proc.stdout[: n_frames * frame_bytes], dtype=np.uint8)
    return [raw[i * frame_bytes : (i + 1) * frame_bytes].reshape((height, width, 3)) for i in range(n_frames)]


def extract_single_frame(video_path: Path, time_sec: float, width: int = 108, height: int = 192) -> np.ndarray | None:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return None
    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-v",
        "error",
        "-ss",
        f"{max(0.0, time_sec):.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-vf",
        f"scale={width}:{height}",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    frame_bytes = width * height * 3
    if proc.returncode != 0 or len(proc.stdout) < frame_bytes:
        return None
    return np.frombuffer(proc.stdout[:frame_bytes], dtype=np.uint8).reshape((height, width, 3))


def evaluate_frame_brightness(
    frame_rgb: np.ndarray,
    min_luma: float = FRAME0_MIN_LUMA,
    min_contrast_std: float = FRAME0_MIN_CONTRAST_STD,
) -> dict[str, Any]:
    """Compute Rec.709 luminance mean and contrast std dev on an RGB24 frame."""
    rgb = frame_rgb.astype(np.float32)
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    mean_luma = float(np.mean(luma))
    contrast_std = float(np.std(luma))
    is_dim = mean_luma < min_luma or contrast_std < min_contrast_std
    return {
        "mean_luma": round(mean_luma, 2),
        "contrast_std": round(contrast_std, 2),
        "is_dim": is_dim,
    }


def compare_frame_to_cover(
    frame0_rgb: np.ndarray,
    cover_rgb: np.ndarray,
    max_diff: float = COVER_FRAME0_MAX_DIFF,
) -> dict[str, Any]:
    """Compare downscaled RGB24 frame 0 against rendered CoverCard image."""
    diff = float(np.mean(np.abs(frame0_rgb.astype(np.float32) - cover_rgb.astype(np.float32))))
    return {
        "mean_abs_diff": round(diff, 2),
        "matches_cover": diff <= max_diff,
    }


def analyze_visual_quality(
    video_path: Path,
    timeline: dict[str, Any],
    specs: dict[str, Any],
    cover_path: Path | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    issues: list[dict[str, Any]] = []

    if specs["width"] != EXPECTED_WIDTH or specs["height"] != EXPECTED_HEIGHT:
        issues.append(
            _issue(
                "critical",
                "visual",
                None,
                f"Resolution {specs['width']}x{specs['height']} != required {EXPECTED_WIDTH}x{EXPECTED_HEIGHT}",
                "invalid_video_spec",
            )
        )
    if abs(specs["fps"] - EXPECTED_FPS) > 0.5:
        issues.append(
            _issue(
                "critical",
                "visual",
                None,
                f"Frame rate {specs['fps']} fps != required {EXPECTED_FPS:.0f} fps",
                "invalid_video_spec",
            )
        )
    if specs["video_codec"].lower() not in ("h264", "avc1"):
        issues.append(
            _issue(
                "critical",
                "visual",
                None,
                f"Video codec '{specs['video_codec']}' != required h264",
                "invalid_video_spec",
            )
        )
    if specs["pix_fmt"].lower() != "yuv420p":
        issues.append(
            _issue(
                "major",
                "visual",
                None,
                f"Pixel format '{specs['pix_fmt']}' != yuv420p (IG/YT compatibility risk)",
                "invalid_pix_fmt",
            )
        )

    # Frame-0 brightness / contrast gate (prevents dim/faded IG & YT thumbnails)
    frame0 = extract_single_frame(video_path, 0.0)
    frame0_stats: dict[str, Any] = {"mean_luma": None, "contrast_std": None, "is_dim": False}
    frame0_cover_diff: float | None = None
    frame0_matches_cover: bool | None = None
    if frame0 is not None:
        frame0_stats = evaluate_frame_brightness(frame0)
        if frame0_stats["is_dim"]:
            issues.append(
                _issue(
                    "critical",
                    "visual",
                    0.0,
                    f"Frame 0 is dim/low-contrast (luma={frame0_stats['mean_luma']:.1f} < {FRAME0_MIN_LUMA:.0f} "
                    f"or std={frame0_stats['contrast_std']:.1f} < {FRAME0_MIN_CONTRAST_STD:.0f})",
                    "dim_frame_0",
                )
            )
        if cover_path is not None and cover_path.exists():
            cover_frame = extract_single_frame(cover_path, 0.0)
            if cover_frame is not None:
                cmp_res = compare_frame_to_cover(frame0, cover_frame)
                frame0_cover_diff = cmp_res["mean_abs_diff"]
                frame0_matches_cover = cmp_res["matches_cover"]
                if not frame0_matches_cover:
                    issues.append(
                        _issue(
                            "critical",
                            "visual",
                            0.0,
                            f"Frame 0 does not match CoverCard (mean_abs_diff={frame0_cover_diff:.2f} > {COVER_FRAME0_MAX_DIFF:.1f}); "
                            "raw hook/code screen may be showing on frame 0",
                            "cover_not_baked",
                        )
                    )

    sample_fps = 2.0
    frames = extract_downscaled_frames(video_path, sample_fps=sample_fps)
    blank_timestamps: list[float] = []
    frozen_spans: list[dict[str, float]] = []
    max_frozen_sec = 0.0

    if frames:
        for idx, fr in enumerate(frames):
            if float(np.std(fr)) < BLANK_FRAME_STD_THRESHOLD:
                blank_timestamps.append(round(idx / sample_fps, 2))
        if blank_timestamps:
            issues.append(
                _issue(
                    "critical",
                    "visual",
                    blank_timestamps[0],
                    f"Detected {len(blank_timestamps)} blank/solid frame(s), first at {blank_timestamps[0]:.2f}s",
                    "blank_or_solid_frame",
                )
            )

        # Frozen frame span detection (> 2.5s unchanged)
        run_len = 0
        run_start_idx = 0
        for idx in range(1, len(frames)):
            diff = float(np.mean(np.abs(frames[idx].astype(np.float32) - frames[idx - 1].astype(np.float32))))
            if diff < FROZEN_DIFF_THRESHOLD:
                if run_len == 0:
                    run_start_idx = idx - 1
                run_len += 1
            else:
                dur = run_len / sample_fps
                if dur > FROZEN_MAX_SEC:
                    max_frozen_sec = max(max_frozen_sec, dur)
                    frozen_spans.append({"start_sec": round(run_start_idx / sample_fps, 2), "duration_sec": round(dur, 2)})
                run_len = 0
        if run_len > 0:
            dur = run_len / sample_fps
            if dur > FROZEN_MAX_SEC:
                max_frozen_sec = max(max_frozen_sec, dur)
                frozen_spans.append({"start_sec": round(run_start_idx / sample_fps, 2), "duration_sec": round(dur, 2)})

        for span in frozen_spans:
            issues.append(
                _issue(
                    "critical",
                    "visual",
                    span["start_sec"],
                    f"Frozen frame detected for {span['duration_sec']:.2f}s starting at {span['start_sec']:.2f}s",
                    "frozen_frame",
                )
            )

    # Confirm scene transitions actually change frame pixels
    steps = timeline.get("steps") or []
    weak_transitions: list[dict[str, Any]] = []
    min_transition_diff = 999.0
    for idx in range(1, len(steps)):
        boundary = float(steps[idx].get("startSec") or 0.0)
        before_fr = extract_single_frame(video_path, max(0.0, boundary - 0.15))
        after_fr = extract_single_frame(video_path, min(max(0.0, specs["duration_sec"] - 0.05), boundary + 0.25))
        if before_fr is not None and after_fr is not None:
            diff = float(np.mean(np.abs(after_fr.astype(np.float32) - before_fr.astype(np.float32))))
            min_transition_diff = min(min_transition_diff, diff)
            if diff < TRANSITION_MIN_DIFF:
                weak_transitions.append({"step_id": steps[idx].get("id"), "at_sec": round(boundary, 2), "diff": round(diff, 2)})
                issues.append(
                    _issue(
                        "warning",
                        "visual",
                        boundary,
                        f"Scene transition into '{steps[idx].get('id')}' has very low pixel change (diff={diff:.2f})",
                        "weak_scene_transition",
                    )
                )

    metrics = {
        "width": specs["width"],
        "height": specs["height"],
        "fps": specs["fps"],
        "video_codec": specs["video_codec"],
        "pix_fmt": specs["pix_fmt"],
        "duration_sec": specs["duration_sec"],
        "frame0_mean_luma": frame0_stats["mean_luma"],
        "frame0_contrast_std": frame0_stats["contrast_std"],
        "frame0_is_dim": frame0_stats["is_dim"],
        "frame0_cover_diff": frame0_cover_diff,
        "frame0_matches_cover": frame0_matches_cover,
        "sampled_frames": len(frames),
        "blank_frame_count": len(blank_timestamps),
        "max_frozen_sec": round(max_frozen_sec, 2),
        "frozen_spans": frozen_spans,
        "min_transition_diff": round(min_transition_diff, 2) if min_transition_diff < 999.0 else None,
        "weak_transitions": weak_transitions,
    }
    return metrics, issues


def evaluate_sync_deltas(
    timeline_steps: list[dict[str, Any]],
    realigned_steps: list[dict[str, Any]],
    warn_tol: float = SYNC_WARN_TOLERANCE_SEC,
    crit_tol: float = SYNC_CRITICAL_TOLERANCE_SEC,
) -> tuple[float, list[dict[str, Any]]]:
    """Compare timeline step boundaries against freshly aligned Whisper boundaries on muxed MP4."""
    issues: list[dict[str, Any]] = []
    max_delta = 0.0
    for tl_step, wa_step in zip(timeline_steps, realigned_steps):
        sid = str(tl_step.get("id") or "step")
        scene = str(tl_step.get("scene") or "").lower()
        tl_start = float(tl_step.get("startSec") or 0.0)
        wa_start = float(wa_step.get("startSec") or 0.0)
        delta = abs(tl_start - wa_start)
        max_delta = max(max_delta, delta)
        if delta > crit_tol:
            issues.append(
                _issue(
                    "critical",
                    "sync",
                    tl_start,
                    f"Step '{sid}' boundary drifted {delta:.2f}s (timeline={tl_start:.2f}s vs muxed_audio={wa_start:.2f}s)",
                    "sync_drift_gt_0_25s",
                )
            )
        elif delta > warn_tol:
            issues.append(
                _issue(
                    "warning",
                    "sync",
                    tl_start,
                    f"Step '{sid}' boundary drifted {delta:.2f}s (exceeds {warn_tol:.2f}s tolerance)",
                    "sync_drift_gt_0_15s",
                )
            )

        dur = float(tl_step.get("endSec") or 0.0) - tl_start
        if scene == "outro":
            if dur > MAX_OUTRO_AUDIT_SEC:
                issues.append(
                    _issue(
                        "warning",
                        "sync",
                        tl_start,
                        f"Outro duration {dur:.2f}s exceeds {MAX_OUTRO_AUDIT_SEC:.1f}s retention target",
                        "outro_too_long",
                    )
                )
            elif dur < MIN_OUTRO_AUDIT_SEC:
                issues.append(
                    _issue(
                        "warning",
                        "sync",
                        tl_start,
                        f"Outro duration {dur:.2f}s appears cut off (< {MIN_OUTRO_AUDIT_SEC:.1f}s)",
                        "outro_cut_off",
                    )
                )
    return round(max_delta, 4), issues


def analyze_sync(
    video_path: Path,
    timeline: dict[str, Any],
    whisper_model: str = gas.DEFAULT_WHISPER_MODEL,
    whisper_language: str = gas.DEFAULT_WHISPER_LANGUAGE,
    skip_whisper: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    tl_steps = timeline.get("steps") or []
    issues: list[dict[str, Any]] = []
    outro_dur = None
    for s in tl_steps:
        if str(s.get("scene") or "").lower() == "outro":
            outro_dur = round(float(s.get("endSec") or 0.0) - float(s.get("startSec") or 0.0), 3)

    if skip_whisper or not tl_steps:
        if outro_dur is not None and outro_dur > MAX_OUTRO_AUDIT_SEC:
            issues.append(
                _issue("warning", "sync", None, f"Outro duration {outro_dur:.2f}s exceeds {MAX_OUTRO_AUDIT_SEC:.1f}s", "outro_too_long")
            )
        return {"whisper_checked": False, "max_boundary_delta_sec": None, "outro_duration_sec": outro_dur}, issues

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return {"whisper_checked": False, "max_boundary_delta_sec": None, "outro_duration_sec": outro_dur}, issues

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=True) as tmp:
        subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-v",
                "error",
                "-i",
                str(video_path),
                "-ac",
                "1",
                "-ar",
                "24000",
                "-c:a",
                "pcm_s16le",
                tmp.name,
            ],
            check=True,
        )
        samples, sr = gas.load_wav_samples(Path(tmp.name))
        dur = len(samples) / float(sr)
        words, lang = gas.transcribe_words_whisper(
            samples,
            sr,
            model_name=whisper_model,
            language=whisper_language,
        )
        realigned, _, _ = gas.align_steps_with_whisper_words(tl_steps, words, dur, fps=gas.FPS)

    max_delta, sync_issues = evaluate_sync_deltas(tl_steps, realigned)
    issues.extend(sync_issues)
    return {
        "whisper_checked": True,
        "whisper_lang": lang,
        "max_boundary_delta_sec": max_delta,
        "outro_duration_sec": outro_dur,
    }, issues


def analyze_compliance(
    episode_data: dict[str, Any] | None,
    timeline: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    issues: list[dict[str, Any]] = []
    slang_hits: list[str] = []
    arrow_hits: list[str] = []
    complexity_errors: list[str] = []
    stale_hits: list[str] = []

    steps = (episode_data or {}).get("steps") or timeline.get("steps") or []
    for step in steps:
        narration = str(step.get("narration") or "")
        for pat in BANNED_SLANG_PATTERNS:
            m = re.search(pat, narration, flags=re.IGNORECASE)
            if m:
                slang_hits.append(f"{step.get('id')}: '{m.group(0)}'")
                issues.append(
                    _issue(
                        "warning",
                        "compliance",
                        step.get("startSec"),
                        f"Banned slang '{m.group(0)}' in narration of step '{step.get('id')}'",
                        "banned_slang",
                    )
                )
        if step.get("scene") == "complexity_race" or step.get("complexity") is not None:
            comp = step.get("complexity")
            if not isinstance(comp, dict) or not isinstance(comp.get("bars"), list) or not comp["bars"]:
                complexity_errors.append(f"{step.get('id')}: missing complexity.bars")
            else:
                for bi, bar in enumerate(comp["bars"]):
                    ve._validate_complexity_bar(bar, f"{step.get('id')}.complexity.bars[{bi}]", complexity_errors)

    for err in complexity_errors:
        issues.append(
            _issue("warning", "compliance", None, f"Complexity bar schema issue: {err}", "invalid_complexity_bars")
        )

    # Check YouTube / Instagram metadata for raw '->'
    if isinstance(episode_data, dict):
        yt = episode_data.get("youtube") or {}
        ig = episode_data.get("instagram") or {}
        for field_name, val in (
            ("youtube.title", yt.get("title")),
            ("youtube.description", yt.get("description")),
            ("instagram.caption", ig.get("caption")),
        ):
            if isinstance(val, str) and "->" in val:
                arrow_hits.append(field_name)
                issues.append(
                    _issue(
                        "critical",
                        "compliance",
                        None,
                        f"Forbidden raw '->' found in {field_name}",
                        "raw_arrow_in_metadata",
                    )
                )

    # Check timeline strings for stale hardcoded labels
    ep_blob = json.dumps(timeline.get("episode") or {})
    for lbl in STALE_LABELS:
        if lbl in ep_blob:
            stale_hits.append(lbl)
            issues.append(
                _issue("major", "compliance", None, f"Stale hardcoded label '{lbl}' detected", "stale_hardcoded_label")
            )

    # Voice-vs-visual parity audit (dual lists, paired gas/cost arrays, ComplexityRace ops text)
    parity_source: dict[str, Any] = (
        episode_data
        if isinstance(episode_data, dict)
        else {**(timeline.get("episode") or {}), "steps": timeline.get("steps") or []}
    )
    parity_warnings = ve.check_visual_narration_parity(parity_source)
    for pw in parity_warnings:
        is_comp_ops = "complexity.bars" in pw
        issues.append(
            _issue(
                "major",
                "parity",
                None,
                pw,
                "complexity_bar_missing_ops" if is_comp_ops else "narration_visual_parity_mismatch",
            )
        )

    metrics = {
        "banned_slang_hits": slang_hits,
        "raw_arrow_fields": arrow_hits,
        "complexity_schema_errors": complexity_errors,
        "stale_label_hits": stale_hits,
        "parity_warnings": parity_warnings,
    }
    return metrics, issues


def compute_score_and_improvements(issues: list[dict[str, Any]]) -> tuple[int, bool, list[str]]:
    score = 100
    has_critical = False
    improvements: list[str] = []
    seen_rules: set[str] = set()

    rule_to_advice = {
        "sync_drift_gt_0_25s": "Switch to --sync-mode per-step or inspect Whisper word anchors to lock step transitions <0.15s.",
        "sync_drift_gt_0_15s": "Review step narration phrasing and sentence breaks so Whisper snaps boundaries within 0.15s.",
        "outro_too_long": "Shorten outro narration to 1 crisp sentence (target 3.5-5.5s) for seamless Shorts looping.",
        "outro_cut_off": "Verify outro audio tail is not trimmed too aggressively; keep >=1.5s brand card.",
        "lufs_out_of_range": "Add ffmpeg loudnorm=I=-14:TP=-1.5:LRA=11 to normalize Shorts loudness to -14 LUFS.",
        "audio_clipping": "Apply true-peak limiter (-1.0 dBTP ceiling) on final audio mix before muxing.",
        "mid_speech_dead_air": "Trim silence pauses longer than 1.2s inside generated TTS voiceover.",
        "sfx_before_3_5s": "Ensure synthesize_sfx_track guard keeps track[:3.5s] strictly zeroed.",
        "invalid_video_spec": "Verify Remotion renders 1080x1920 @ 30fps H.264 before publishing.",
        "invalid_pix_fmt": "Transcode MP4 with -pix_fmt yuv420p for universal YouTube/IG compatibility.",
        "blank_or_solid_frame": "Verify frame-0 full opacity and component rendering across every scene.",
        "dim_frame_0": "Bake CoverCard onto first 3 frames and set thumb_offset=0 / cover_url so IG/YT covers stay bright.",
        "cover_not_baked": "Bake out/cover.png into the first 3 frames of out/final.mp4 using -loop 1 overlay enable='lt(n,3)':shortest=1.",
        "frozen_frame": "Add subtle micro-motion every 2-3 seconds so active trace steps stay visually alive.",
        "weak_scene_transition": "Add distinct slide/scale cue on scene transitions so consecutive steps differ clearly.",
        "banned_slang": "Remove banned slang words from episode narration JSON before TTS generation.",
        "raw_arrow_in_metadata": "Replace raw '->' with '→' or 'to' in YouTube/Instagram metadata.",
        "invalid_complexity_bars": "Ensure complexity.bars matches {label, notation, displayOps, ratio, color, badge} or alternate schema.",
        "complexity_bar_missing_ops": "Populate visible displayOps/detail/notation on every ComplexityRace bar so both bars show readable metrics.",
        "narration_visual_parity_mismatch": "Supply explicit list1/list2 or paired gas/cost arrays whenever narration references dual/paired data structures.",
        "stale_hardcoded_label": "Replace hardcoded SORTED ARRAY / TARGET SUM with dynamic episode labels.",
    }

    for item in issues:
        sev = str(item.get("severity") or "").lower()
        if sev == "critical":
            score -= 30
            has_critical = True
        elif sev in ("major", "warning"):
            score -= 12
        else:
            score -= 5
        rule = item["auto_rule"]
        if rule not in seen_rules:
            seen_rules.add(rule)
            if rule in rule_to_advice:
                improvements.append(rule_to_advice[rule])

    score = max(0, min(100, score))
    passed = (not has_critical) and score >= 85
    return score, passed, improvements


def find_expired_feedback_files(
    files: list[dict[str, Any]],
    now_utc: dt.datetime,
    retention_days: int = RETENTION_DAYS,
) -> list[dict[str, Any]]:
    """Return feedback JSON metadata entries strictly older than retention_days."""
    cutoff = now_utc - dt.timedelta(days=retention_days)
    expired: list[dict[str, Any]] = []
    for f in files:
        name = str(f.get("name") or "")
        if not name.lower().startswith("feedback_") or not name.lower().endswith(".json"):
            continue
        file_dt: dt.datetime | None = None
        m = _FEEDBACK_DATE_RE.search(name)
        if m:
            try:
                file_dt = dt.datetime.strptime(m.group(1), "%Y-%m-%d").replace(tzinfo=dt.timezone.utc)
            except ValueError:
                file_dt = None
        if file_dt is None and f.get("createdTime"):
            try:
                raw_ts = str(f["createdTime"]).replace("Z", "+00:00")
                file_dt = dt.datetime.fromisoformat(raw_ts)
                if file_dt.tzinfo is None:
                    file_dt = file_dt.replace(tzinfo=dt.timezone.utc)
            except ValueError:
                file_dt = None
        if file_dt is not None and file_dt < cutoff:
            expired.append(f)
    return expired


def upload_and_prune_feedback(
    report_path: Path,
    remote_name: str,
    folder_id: str,
    retention_days: int = RETENTION_DAYS,
) -> tuple[str | None, int]:
    """Upload feedback JSON to ScriptWise_Feedback and delete reports older than 30 days."""
    from googleapiclient.http import MediaFileUpload
    import gdrive_queue

    service = gdrive_queue.build_drive_service()
    media = MediaFileUpload(str(report_path), mimetype="application/json", resumable=False)
    created = (
        service.files()
        .create(
            body={"name": remote_name, "parents": [folder_id]},
            media_body=media,
            fields="id, name",
            supportsAllDrives=True,
        )
        .execute()
    )
    uploaded_id = created.get("id")
    print(f"[AUDIT] Uploaded '{remote_name}' (id={uploaded_id}) to ScriptWise_Feedback ({folder_id}).", flush=True)

    query = f"'{folder_id}' in parents and trashed = false"
    listing = (
        service.files()
        .list(
            q=query,
            pageSize=100,
            fields="files(id, name, createdTime)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        )
        .execute()
    )
    expired = find_expired_feedback_files(
        listing.get("files", []),
        now_utc=dt.datetime.now(dt.timezone.utc),
        retention_days=retention_days,
    )
    pruned = 0
    for old in expired:
        try:
            service.files().delete(fileId=old["id"], supportsAllDrives=True).execute()
            pruned += 1
            print(f"[AUDIT] Pruned expired feedback report: {old.get('name')} ({old.get('id')})", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[AUDIT] Warning: failed to prune {old.get('name')}: {exc}", file=sys.stderr, flush=True)
    return uploaded_id, pruned


def run_audit(
    video_path: Path,
    timeline_path: Path,
    vo_path: Path | None = None,
    sfx_path: Path | None = None,
    episode_path: Path | None = None,
    cover_path: Path | None = None,
    skip_whisper: bool = False,
    whisper_model: str = gas.DEFAULT_WHISPER_MODEL,
    whisper_language: str = gas.DEFAULT_WHISPER_LANGUAGE,
) -> dict[str, Any]:
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    episode_data = (
        json.loads(episode_path.read_text(encoding="utf-8"))
        if (episode_path and episode_path.exists())
        else None
    )
    ep_id = str((timeline.get("episode") or {}).get("id") or (episode_data or {}).get("id") or "episode")
    now_utc = dt.datetime.now(dt.timezone.utc)
    run_id = os.environ.get("GITHUB_RUN_ID") or "local"

    specs = probe_video_specs(video_path)
    duration_sec = specs["duration_sec"] or float(timeline.get("durationSec") or 0.0)

    sync_metrics, sync_issues = analyze_sync(
        video_path, timeline, whisper_model=whisper_model, whisper_language=whisper_language, skip_whisper=skip_whisper
    )
    audio_metrics, audio_issues = analyze_audio_quality(video_path, sfx_path, duration_sec)
    visual_metrics, visual_issues = analyze_visual_quality(video_path, timeline, specs, cover_path=cover_path)
    comp_metrics, comp_issues = analyze_compliance(episode_data, timeline)

    all_issues = sync_issues + audio_issues + visual_issues + comp_issues
    score, passed, improvements = compute_score_and_improvements(all_issues)

    return {
        "episode": ep_id,
        "run_id": str(run_id),
        "timestamp_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "quality_score_0_100": score,
        "passed": passed,
        "metrics": {
            "sync": sync_metrics,
            "audio": audio_metrics,
            "visual": visual_metrics,
            "compliance": comp_metrics,
            "vo_present": bool(vo_path and vo_path.exists()),
        },
        "issues_found": all_issues,
        "next_video_improvements": improvements,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Post-upload QA audit agent for ScriptWise Shorts.")
    parser.add_argument("--video", default="out/scriptwise_short.mp4")
    parser.add_argument("--timeline", default="public/timeline.json")
    parser.add_argument("--vo", default="public/vo.wav")
    parser.add_argument("--sfx", default="public/sfx.wav")
    parser.add_argument("--cover", default=None, help="Optional path to rendered CoverCard PNG for frame-0 match check.")
    parser.add_argument("--episode", default=None)
    parser.add_argument("--output", default=None, help="Optional local output path for feedback JSON.")
    parser.add_argument(
        "--feedback-folder-id",
        default=os.environ.get("DRIVE_FEEDBACK_FOLDER_ID") or DEFAULT_FEEDBACK_FOLDER_ID,
    )
    parser.add_argument("--retention-days", type=int, default=RETENTION_DAYS)
    parser.add_argument("--whisper-model", default=os.environ.get("WHISPER_MODEL") or gas.DEFAULT_WHISPER_MODEL)
    parser.add_argument("--whisper-language", default=os.environ.get("WHISPER_LANGUAGE") or gas.DEFAULT_WHISPER_LANGUAGE)
    parser.add_argument("--skip-whisper", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Skip Google Drive upload and pruning.")
    args = parser.parse_args()

    video_path = Path(args.video)
    timeline_path = Path(args.timeline)
    if not video_path.exists():
        print(f"[AUDIT] ERROR: Video not found: {video_path}", file=sys.stderr)
        return 1
    if not timeline_path.exists():
        print(f"[AUDIT] ERROR: Timeline not found: {timeline_path}", file=sys.stderr)
        return 1

    vo_path = Path(args.vo) if args.vo else None
    sfx_path = Path(args.sfx) if args.sfx else None
    cover_path = Path(args.cover) if args.cover else None
    episode_path = Path(args.episode) if args.episode else None

    report = run_audit(
        video_path=video_path,
        timeline_path=timeline_path,
        vo_path=vo_path,
        sfx_path=sfx_path,
        episode_path=episode_path,
        cover_path=cover_path,
        skip_whisper=args.skip_whisper,
        whisper_model=args.whisper_model,
        whisper_language=args.whisper_language,
    )

    date_str = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    safe_ep = re.sub(r"[^a-zA-Z0-9_-]", "_", report["episode"])
    remote_name = f"feedback_{safe_ep}_{date_str}.json"
    out_path = Path(args.output) if args.output else Path("out") / remote_name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(
        f"[AUDIT] Episode={report['episode']} | score={report['quality_score_0_100']}/100 | "
        f"passed={report['passed']} | issues={len(report['issues_found'])}",
        flush=True,
    )
    for iss in report["issues_found"]:
        print(f"[AUDIT]   [{iss['severity'].upper()}] {iss['auto_rule']}: {iss['message']}", flush=True)

    # Write concise audit summary to GitHub Actions job summary when available
    gh_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if gh_summary:
        with open(gh_summary, "a", encoding="utf-8") as fh:
            fh.write(f"\n### Post-Upload QA Audit — `{report['episode']}`\n")
            fh.write(f"- **Quality Score:** `{report['quality_score_0_100']}/100` ({'PASS' if report['passed'] else 'FAIL'})\n")
            fh.write(f"- **Issues Found:** {len(report['issues_found'])}\n")
            if report["next_video_improvements"]:
                fh.write("- **Next Video Improvements:**\n")
                for tip in report["next_video_improvements"]:
                    fh.write(f"  - {tip}\n")

    if not args.dry_run:
        if os.environ.get("GOOGLE_DRIVE_CREDENTIALS", "").strip():
            try:
                upload_and_prune_feedback(
                    report_path=out_path,
                    remote_name=remote_name,
                    folder_id=args.feedback_folder_id,
                    retention_days=args.retention_days,
                )
            except Exception as exc:  # noqa: BLE001
                print(
                    f"[AUDIT] Warning: Drive feedback upload skipped/failed ({exc}). "
                    f"Ensure ScriptWise_Feedback ({args.feedback_folder_id}) is shared with the service account.",
                    file=sys.stderr,
                    flush=True,
                )
        else:
            print("[AUDIT] GOOGLE_DRIVE_CREDENTIALS not set; skipping Drive feedback upload.", flush=True)
    else:
        print(f"[AUDIT] Dry-run complete. Report saved locally to {out_path}", flush=True)

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
