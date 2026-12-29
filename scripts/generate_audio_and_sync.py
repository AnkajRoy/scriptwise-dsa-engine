#!/usr/bin/env python3
"""Generate Hinglish voiceover via Gemini 2.5 Flash TTS, detect speech pauses,
synthesize UI SFX strictly after 3.5s, and emit public/vo.wav, public/sfx.wav,
and public/timeline.json with zero audio/visual sync drift.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np
import requests

FPS = 30
VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920
DEFAULT_SAMPLE_RATE = 24000
SFX_START_AFTER_SEC = 3.5
GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"
DEFAULT_VOICE_NAME = "Puck"
GEMINI_VOICE_NAME = os.environ.get("TTS_VOICE", DEFAULT_VOICE_NAME).strip() or DEFAULT_VOICE_NAME
DEFAULT_TTS_ATEMPO = 1.06
TTS_STYLE_PREFIX = (
    "Speak in a warm, natural, friendly Indian tech creator voice having a casual "
    "conversation in Hinglish. Use natural breathing pauses, lively pitch variation, "
    "and a relaxed smile — never robotic or newsreader-like:"
)
DEFAULT_RETRY_DELAYS = (5, 15, 30, 60)


def apply_atempo(wav_path: Path, tempo: float) -> None:
    """Apply gentle ffmpeg atempo speedup (e.g. 1.06) to WAV in-place without pitch shift."""
    if abs(tempo - 1.0) < 1e-3:
        return
    if not (0.5 <= tempo <= 2.0):
        raise ValueError(f"TTS_ATEMPO must be between 0.5 and 2.0, got {tempo}")
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        print(
            f"[TTS] Warning: ffmpeg not found on PATH; skipping atempo={tempo}.",
            file=sys.stderr,
            flush=True,
        )
        return
    tmp_path = wav_path.with_name(f"{wav_path.stem}_tempo.wav")
    print(f"[TTS] Applying ffmpeg atempo={tempo:.2f} for natural pacing...", flush=True)
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-v",
            "error",
            "-i",
            str(wav_path),
            "-filter:a",
            f"atempo={tempo:.4f}",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(tmp_path),
        ],
        check=True,
    )
    tmp_path.replace(wav_path)


def parse_sample_rate(mime_type: str, default: int = DEFAULT_SAMPLE_RATE) -> int:
    match = re.search(r"rate=(\d+)", mime_type or "")
    return int(match.group(1)) if match else default


def pcm_bytes_to_wav(pcm_bytes: bytes, sample_rate: int) -> bytes:
    """Wrap raw 16-bit signed LE mono PCM bytes in a valid WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def generate_tts_wav(
    script_text: str,
    api_key: str,
    voice_name: str = GEMINI_VOICE_NAME,
    model: str = GEMINI_TTS_MODEL,
) -> tuple[bytes, int]:
    """Call Gemini 2.5 Flash TTS REST API with 429/5xx retry backoff."""
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent"
    )
    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "text": f"{TTS_STYLE_PREFIX}\n\n{script_text}"
                    }
                ]
            }
        ],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {
                        "voiceName": voice_name,
                    }
                }
            },
        },
    }

    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    last_error: Exception | None = None
    for attempt in range(len(DEFAULT_RETRY_DELAYS) + 1):
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=180)
            if resp.status_code == 200:
                data = resp.json()
                candidates = data.get("candidates") or []
                for cand in candidates:
                    parts = (cand.get("content") or {}).get("parts") or []
                    for part in parts:
                        inline = part.get("inlineData") or {}
                        b64_data = inline.get("data")
                        mime = inline.get("mimeType", "")
                        if b64_data:
                            raw = base64.b64decode(b64_data)
                            if raw[:4] == b"RIFF":
                                with wave.open(io.BytesIO(raw), "rb") as wf:
                                    return raw, wf.getframerate()
                            sample_rate = parse_sample_rate(mime, DEFAULT_SAMPLE_RATE)
                            return pcm_bytes_to_wav(raw, sample_rate), sample_rate
                raise RuntimeError(f"Gemini TTS response contained no audio data: {data}")

            if resp.status_code in (429, 500, 502, 503, 504):
                retry_after = resp.headers.get("Retry-After")
                if attempt < len(DEFAULT_RETRY_DELAYS):
                    delay = (
                        float(retry_after)
                        if retry_after and retry_after.replace(".", "", 1).isdigit()
                        else float(DEFAULT_RETRY_DELAYS[attempt])
                    )
                    print(
                        f"[TTS] HTTP {resp.status_code} on attempt {attempt + 1}. "
                        f"Retrying in {delay:.1f}s...",
                        file=sys.stderr,
                    )
                    time.sleep(delay)
                    continue
                raise RuntimeError(
                    f"Gemini TTS failed after retries (HTTP {resp.status_code}): {resp.text[:500]}"
                )

            raise RuntimeError(
                f"Gemini TTS error (HTTP {resp.status_code}): {resp.text[:500]}"
            )
        except requests.RequestException as exc:
            last_error = exc
            if attempt < len(DEFAULT_RETRY_DELAYS):
                delay = float(DEFAULT_RETRY_DELAYS[attempt])
                print(
                    f"[TTS] Network error ({exc}) on attempt {attempt + 1}. "
                    f"Retrying in {delay:.1f}s...",
                    file=sys.stderr,
                )
                time.sleep(delay)
                continue
            raise RuntimeError(f"Gemini TTS network failure after retries: {exc}") from exc

    raise RuntimeError(f"Gemini TTS failed: {last_error}")


def load_wav_samples(wav_path: Path) -> tuple[np.ndarray, int]:
    """Read WAV file into normalized float32 mono array (-1..1) and sample rate."""
    with wave.open(str(wav_path), "rb") as wf:
        sample_rate = wf.getframerate()
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if sampwidth == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sampwidth == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sampwidth} bytes")

    if n_channels > 1:
        data = data.reshape(-1, n_channels).mean(axis=1)

    return data, sample_rate


def write_wav_samples(wav_path: Path, samples: np.ndarray, sample_rate: int) -> None:
    """Write normalized float32 mono array to 16-bit PCM WAV."""
    clipped = np.clip(samples, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype("<i2")
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())


def detect_speech_pauses(
    samples: np.ndarray,
    sample_rate: int,
    window_ms: float = 25.0,
    min_pause_ms: float = 160.0,
    threshold_ratio: float = 0.08,
) -> list[float]:
    """Find midpoint timestamps (in seconds) of natural speech pauses using RMS energy."""
    if len(samples) == 0:
        return []

    win = max(1, int(sample_rate * window_ms / 1000.0))
    n_wins = len(samples) // win
    if n_wins == 0:
        return []

    trimmed = samples[: n_wins * win].reshape(n_wins, win)
    rms = np.sqrt(np.mean(trimmed * trimmed, axis=1))
    peak = float(np.percentile(rms, 95)) if np.any(rms > 0) else 0.0
    if peak <= 1e-6:
        return []

    threshold = max(0.008, peak * threshold_ratio)
    is_silent = rms < threshold
    min_windows = max(1, int(math.ceil(min_pause_ms / window_ms)))

    pauses: list[float] = []
    run_start: int | None = None
    for i, silent in enumerate(is_silent):
        if silent and run_start is None:
            run_start = i
        elif not silent and run_start is not None:
            run_len = i - run_start
            # Ignore leading/trailing silence
            if run_len >= min_windows and run_start > 2 and i < n_wins - 2:
                mid_sec = ((run_start + i) / 2.0) * (window_ms / 1000.0)
                pauses.append(round(mid_sec, 4))
            run_start = None
    return pauses


def estimate_step_weights(steps: list[dict[str, Any]]) -> list[float]:
    """Compute proportional duration weights from explicit weight or narration word count."""
    weights: list[float] = []
    for step in steps:
        if step.get("weight") is not None and float(step["weight"]) > 0:
            weights.append(float(step["weight"]))
        else:
            words = len((step.get("narration") or step.get("caption") or "").split())
            weights.append(float(max(4, words)))
    return weights


def map_steps_to_timeline(
    steps: list[dict[str, Any]],
    duration_sec: float,
    pauses_sec: list[float],
    fps: int = FPS,
) -> tuple[list[dict[str, Any]], int]:
    """Proportionally map steps to total audio duration, snapping boundaries to pauses."""
    total_frames = max(1, int(round(duration_sec * fps)))
    weights = estimate_step_weights(steps)
    total_weight = sum(weights)

    raw_boundaries: list[float] = [0.0]
    acc = 0.0
    for w in weights[:-1]:
        acc += w
        raw_boundaries.append((acc / total_weight) * duration_sec)
    raw_boundaries.append(duration_sec)

    # Snap internal boundaries to nearest speech pause within a small tolerance
    snapped: list[float] = [0.0]
    max_snap_delta = min(0.75, max(0.35, duration_sec / max(1, len(steps)) * 0.28))
    used_pauses: set[int] = set()
    for i in range(1, len(raw_boundaries) - 1):
        target = raw_boundaries[i]
        best_idx = -1
        best_dist = max_snap_delta
        for p_idx, p_time in enumerate(pauses_sec):
            if p_idx in used_pauses:
                continue
            if p_time <= snapped[-1] + 0.4 or p_time >= duration_sec - 0.4:
                continue
            dist = abs(p_time - target)
            if dist < best_dist:
                best_dist = dist
                best_idx = p_idx
        if best_idx >= 0:
            used_pauses.add(best_idx)
            snapped.append(pauses_sec[best_idx])
        else:
            snapped.append(max(snapped[-1] + 0.4, target))
    snapped.append(duration_sec)

    # Convert to gapless integer frame boundaries summing exactly to total_frames
    frame_bounds: list[int] = [0]
    for i in range(1, len(snapped) - 1):
        f = int(round(snapped[i] * fps))
        remaining_steps = len(snapped) - 1 - i
        f = max(frame_bounds[-1] + 1, min(total_frames - remaining_steps, f))
        frame_bounds.append(f)
    frame_bounds.append(total_frames)

    mapped_steps: list[dict[str, Any]] = []
    for i, step in enumerate(steps):
        sf = frame_bounds[i]
        ef = frame_bounds[i + 1]
        entry = dict(step)
        entry["weight"] = round(weights[i], 3)
        entry["startFrame"] = sf
        entry["endFrame"] = ef
        entry["durationInFrames"] = ef - sf
        entry["startSec"] = round(sf / fps, 4)
        entry["endSec"] = round(ef / fps, 4)
        mapped_steps.append(entry)

    return mapped_steps, total_frames


def _synth_pop(sample_rate: int, duration_sec: float = 0.085) -> np.ndarray:
    n = int(sample_rate * duration_sec)
    t = np.linspace(0.0, duration_sec, n, endpoint=False)
    freq = np.linspace(620.0, 240.0, n)
    phase = 2.0 * np.pi * np.cumsum(freq) / sample_rate
    env = np.exp(-t * 42.0) * np.sin(np.pi * np.minimum(1.0, t / 0.008) * 0.5)
    return (0.28 * np.sin(phase) * env).astype(np.float32)


def _synth_whoosh(sample_rate: int, duration_sec: float = 0.28) -> np.ndarray:
    n = int(sample_rate * duration_sec)
    rng = np.random.default_rng(42)
    noise = rng.normal(0.0, 1.0, n).astype(np.float32)
    # Soften noise with moving average for a smooth airy whoosh
    kernel_size = max(5, int(sample_rate * 0.0014))
    kernel = np.ones(kernel_size, dtype=np.float32) / kernel_size
    smooth = np.convolve(noise, kernel, mode="same")
    # Secondary gentle sweep tone
    t = np.linspace(0.0, duration_sec, n, endpoint=False)
    env = np.hanning(n).astype(np.float32) ** 1.4
    sweep = np.sin(2.0 * np.pi * np.cumsum(np.linspace(180.0, 520.0, n)) / sample_rate)
    return (0.22 * smooth * env + 0.04 * sweep * env).astype(np.float32)


def _synth_match_chime(sample_rate: int, duration_sec: float = 0.36) -> np.ndarray:
    n = int(sample_rate * duration_sec)
    t = np.linspace(0.0, duration_sec, n, endpoint=False)
    env1 = np.exp(-t * 9.5)
    env2 = np.where(t >= 0.06, np.exp(-(t - 0.06) * 10.5), 0.0)
    tone1 = np.sin(2.0 * np.pi * 523.25 * t) * env1  # C5
    tone2 = np.sin(2.0 * np.pi * 659.25 * np.maximum(0.0, t - 0.06)) * env2  # E5
    return (0.18 * (tone1 + tone2)).astype(np.float32)


def synthesize_sfx_track(
    mapped_steps: list[dict[str, Any]],
    total_samples: int,
    sample_rate: int,
    sfx_start_after_sec: float = SFX_START_AFTER_SEC,
) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """Generate SFX track with strictly ZERO audio before sfx_start_after_sec (3.5s)."""
    track = np.zeros(total_samples, dtype=np.float32)
    guard_sample = int(math.ceil(sfx_start_after_sec * sample_rate))
    events: list[dict[str, Any]] = []

    sfx_bank = {
        "pop": _synth_pop(sample_rate),
        "whoosh": _synth_whoosh(sample_rate),
        "match": _synth_match_chime(sample_rate),
    }

    for step in mapped_steps:
        sfx_kind = step.get("sfx", "pop")
        if sfx_kind in (None, "none") or sfx_kind not in sfx_bank:
            continue

        start_sec = float(step["startSec"])
        if start_sec < sfx_start_after_sec:
            continue

        start_sample = max(guard_sample, int(round(start_sec * sample_rate)))
        if start_sample >= total_samples:
            continue

        sound = sfx_bank[sfx_kind]
        end_sample = min(total_samples, start_sample + len(sound))
        track[start_sample:end_sample] += sound[: end_sample - start_sample]

        events.append(
            {
                "type": sfx_kind,
                "timeSec": round(start_sample / sample_rate, 4),
                "frame": int(step["startFrame"]),
                "stepId": step["id"],
            }
        )

    # Hard safety invariant: zero SFX in the first 3.5 seconds.
    if guard_sample > 0:
        track[: min(guard_sample, total_samples)] = 0.0
    assert np.all(track[: min(guard_sample, total_samples)] == 0.0), (
        f"SFX guard violated within first {sfx_start_after_sec}s"
    )

    track = np.clip(track, -1.0, 1.0)
    return track, events


def build_dry_run_duration(steps: list[dict[str, Any]]) -> float:
    """Estimate natural Hinglish speaking duration at ~2.6 words/sec for dry-run previews."""
    total_words = sum(
        len((s.get("narration") or s.get("caption") or "").split()) for s in steps
    )
    return round(max(24.0, total_words / 2.6 + len(steps) * 0.45), 2)


_RECIPIENT_COLORS = ("#38BDF8", "#818CF8", "#F472B6", "#FACC15", "#34D399", "#FB923C")


def _make_initials(name: str) -> str:
    parts = [p for p in re.split(r"\s+", name.strip()) if p]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][0].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def _normalize_code(raw_code: Any) -> dict[str, Any]:
    if isinstance(raw_code, dict):
        return {
            "filename": raw_code.get("filename", "solution.py"),
            "language": raw_code.get("language", "python"),
            "lines": list(raw_code.get("lines") or []),
        }
    if isinstance(raw_code, list):
        return {
            "filename": "solution.py",
            "language": "python",
            "lines": [str(line) for line in raw_code],
        }
    return {"filename": "solution.py", "language": "python", "lines": []}


def _normalize_recipients(raw_episode: dict[str, Any]) -> list[dict[str, Any]]:
    if raw_episode.get("outroRecipients"):
        return list(raw_episode["outroRecipients"])
    outro = raw_episode.get("outro") or {}
    friends = outro.get("share_friends") or []
    selected = str(outro.get("selected_friend") or "").strip().lower()
    if not friends:
        return []
    recipients: list[dict[str, Any]] = []
    for idx, name in enumerate(friends):
        label = str(name).strip()
        recipients.append(
            {
                "name": label,
                "initials": _make_initials(label),
                "selected": label.lower() == selected,
                "accentColor": _RECIPIENT_COLORS[idx % len(_RECIPIENT_COLORS)],
            }
        )
    return recipients


def _build_complexity_config(raw_complexity: Any) -> dict[str, Any] | None:
    if not isinstance(raw_complexity, dict):
        return None
    if "bars" in raw_complexity:
        return raw_complexity
    naive = raw_complexity.get("naive") or {}
    optimal = raw_complexity.get("optimal") or {}
    if not naive and not optimal:
        return None
    bars: list[dict[str, Any]] = []
    if naive:
        time_lbl = naive.get("time", "O(n)")
        space_lbl = naive.get("space", "O(n)")
        bars.append(
            {
                "label": naive.get("label", "Naive"),
                "notation": f"{time_lbl} / {space_lbl}",
                "operations": 10000,
                "displayOps": f"Space {space_lbl}",
                "ratio": 1.0,
                "color": "#F87171",
                "badge": "EXTRA MEM" if "n" in str(space_lbl) else "SLOWER",
            }
        )
    if optimal:
        time_lbl = optimal.get("time", "O(n)")
        space_lbl = optimal.get("space", "O(1)")
        bars.append(
            {
                "label": optimal.get("label", "Optimal"),
                "notation": f"{time_lbl} / {space_lbl}",
                "operations": 1,
                "displayOps": f"Space {space_lbl}",
                "ratio": 0.18,
                "color": "#34D399",
                "badge": "OPTIMAL",
            }
        )
    return {
        "title": "Complexity Comparison",
        "subtitle": "Time & Space trade-off",
        "bars": bars,
    }


def _infer_active_lines(step: dict[str, Any], code_lines: list[str]) -> list[int]:
    if step.get("activeLines") is not None:
        return list(step["activeLines"])
    if not code_lines:
        return []
    sid = str(step.get("id", "")).lower()
    status = str(step.get("status", "")).lower()
    n = len(code_lines)
    if sid == "hook":
        return [1]
    if sid == "setup":
        return [i for i in (1, 2) if i <= n]
    if status == "match" and sid == "done":
        return [n]
    if status == "match":
        return [i for i in (3, 4, 6, 7) if i <= n]
    if status == "compare":
        return [i for i in (3, 4) if i <= n]
    return [1]


def normalize_episode(raw_episode: dict[str, Any]) -> dict[str, Any]:
    """Normalize either the full day01 schema or the compact Drive queue schema (day02+)."""
    ep = dict(raw_episode)
    outro = ep.get("outro") if isinstance(ep.get("outro"), dict) else {}

    # Derive dayLabel cleanly (supports both 'dayLabel' string and numeric 'day')
    if not ep.get("dayLabel"):
        day_num = ep.get("day")
        if day_num is not None:
            try:
                ep["dayLabel"] = f"DAY {int(day_num):02d}/30"
            except (TypeError, ValueError):
                ep["dayLabel"] = str(day_num)
        else:
            m = re.search(r"day\s*0*(\d+)", str(ep.get("id", "")), re.IGNORECASE)
            ep["dayLabel"] = f"DAY {int(m.group(1)):02d}/30" if m else "SCRIPTWISE"

    ep["id"] = str(ep.get("id") or "episode")
    ep["series"] = str(ep.get("series") or outro.get("brand") or "ScriptWise")
    ep["handle"] = str(ep.get("handle") or outro.get("handle") or "@stackbyankaj")
    ep["title"] = str(ep.get("title") or ep["id"])

    if not ep.get("subtitle"):
        comp = ep.get("complexity")
        if isinstance(comp, dict) and isinstance(comp.get("optimal"), dict):
            opt = comp["optimal"]
            ep["subtitle"] = f"Time {opt.get('time', 'O(n)')} • Space {opt.get('space', 'O(1)')}"
        else:
            ep["subtitle"] = str(ep.get("series", ""))

    ep["code"] = _normalize_code(ep.get("code"))
    ep["outroRecipients"] = _normalize_recipients(ep)

    # Extract pointer metadata (e.g. L/R colors from top-level 'pointers')
    ptr_defs = ep.get("pointers") if isinstance(ep.get("pointers"), list) else []
    ptr_colors: dict[str, str] = {}
    for p in ptr_defs:
        if isinstance(p, dict) and p.get("name"):
            ptr_colors[str(p["name"])] = str(p.get("color") or "#38BDF8")

    array_vals = ep.get("array") or []
    code_lines = ep["code"]["lines"]
    complexity_cfg = _build_complexity_config(ep.get("complexity"))

    raw_steps = ep.get("steps") or []
    norm_steps: list[dict[str, Any]] = []
    prev_left: int | None = None
    prev_right: int | None = None
    matched_indices: set[int] = set()

    for idx, raw_step in enumerate(raw_steps):
        s = dict(raw_step)
        sid = str(s.get("id") or f"step_{idx + 1}")
        status = str(s.get("status") or "").lower()
        narration = str(s.get("narration") or s.get("caption") or "").strip()
        badge = str(s.get("badge") or s.get("expressionBadge") or "")

        # Already full-schema step? Preserve fields and fill missing defaults.
        if "scene" in s and "phaseLabel" in s and "title" in s and "caption" in s:
            s.setdefault("narration", narration)
            s.setdefault("expressionTone", "neutral")
            norm_steps.append(s)
            continue

        # Map compact step schema -> Remotion scene
        if sid == "outro" or status == "done":
            scene = "outro"
        elif sid == "hook":
            scene = "hook"
        elif "complex" in sid:
            scene = "complexity_race"
        elif sid == "done":
            scene = "summary"
        else:
            scene = "optimal"

        left = s.get("left")
        right = s.get("right")
        if left is not None:
            left = int(left)
        if right is not None:
            right = int(right)

        # Build pointers with smooth prevIndex gliding
        pointers: list[dict[str, Any]] = []
        if s.get("pointers"):
            pointers = list(s["pointers"])
        elif left is not None or right is not None:
            if left is not None:
                pointers.append(
                    {
                        "id": "L",
                        "label": "L",
                        "index": left,
                        "prevIndex": prev_left if prev_left is not None else left,
                        "color": ptr_colors.get("L", "#38BDF8"),
                        "position": "top",
                    }
                )
            if right is not None:
                pointers.append(
                    {
                        "id": "R",
                        "label": "R",
                        "index": right,
                        "prevIndex": prev_right if prev_right is not None else right,
                        "color": ptr_colors.get("R", "#F472B6"),
                        "position": "top",
                    }
                )

        # Build cellStates
        cell_states: dict[str, str] = {}
        if s.get("cellStates"):
            cell_states = dict(s["cellStates"])
        else:
            for mi in matched_indices:
                cell_states[str(mi)] = "green"
            if status == "compare":
                if left is not None:
                    cell_states[str(left)] = "yellow"
                if right is not None:
                    cell_states[str(right)] = "yellow"
            elif status == "match":
                if sid == "done" and array_vals:
                    for i in range(len(array_vals)):
                        cell_states[str(i)] = "green"
                        matched_indices.add(i)
                else:
                    if left is not None:
                        cell_states[str(left)] = "green"
                        matched_indices.add(left)
                    if right is not None:
                        cell_states[str(right)] = "green"
                        matched_indices.add(right)
            elif status == "discard":
                if left is not None:
                    cell_states[str(left)] = "red"
                if right is not None:
                    cell_states[str(right)] = "red"

        tone_map = {
            "match": "green",
            "done": "green",
            "compare": "yellow",
            "discard": "red",
            "idle": "neutral",
        }
        expression_tone = s.get("expressionTone") or tone_map.get(status, "neutral")

        if s.get("sfx") is not None:
            sfx = s["sfx"]
        elif scene == "hook" or status == "idle":
            sfx = "none"
        elif scene == "complexity_race":
            sfx = "whoosh"
        elif status == "match":
            sfx = "match"
        else:
            sfx = "pop"

        phase_label = (
            str(s.get("phaseLabel"))
            if s.get("phaseLabel")
            else ("DAY NEXT" if scene == "outro" else sid.replace("_", " ").upper())
        )
        step_title = str(s.get("title") or (ep["title"] if scene == "hook" else badge or phase_label))
        caption = str(s.get("caption") or narration)

        norm_step: dict[str, Any] = {
            "id": sid,
            "scene": scene,
            "phaseLabel": phase_label,
            "title": step_title,
            "caption": caption,
            "narration": narration,
            "weight": s.get("weight"),
            "sfx": sfx,
            "cellStates": cell_states,
            "pointers": pointers,
            "expressionBadge": badge or None,
            "expressionTone": expression_tone,
            "activeLines": _infer_active_lines(s, code_lines),
        }
        if scene == "complexity_race" and complexity_cfg:
            norm_step["complexity"] = complexity_cfg
            comp = ep.get("complexity") or {}
            bullets: list[str] = []
            if isinstance(comp.get("naive"), dict):
                n_item = comp["naive"]
                bullets.append(
                    f"{n_item.get('label', 'Naive')}: Time {n_item.get('time', '')}, Space {n_item.get('space', '')}"
                )
            if isinstance(comp.get("optimal"), dict):
                o_item = comp["optimal"]
                bullets.append(
                    f"{o_item.get('label', 'Optimal')}: Time {o_item.get('time', '')}, Space {o_item.get('space', '')}"
                )
            if bullets:
                norm_step["bullets"] = bullets
        elif scene == "summary" and isinstance(ep.get("complexity"), dict):
            opt = ep["complexity"].get("optimal") or {}
            if isinstance(opt, dict):
                norm_step["bullets"] = [
                    f"Time: {opt.get('time', 'O(n)')}  •  Space: {opt.get('space', 'O(1)')}",
                ]

        norm_steps.append(norm_step)
        if left is not None:
            prev_left = left
        if right is not None:
            prev_right = right

    ep["steps"] = norm_steps
    return ep


def build_timeline_payload(
    episode: dict[str, Any],
    mapped_steps: list[dict[str, Any]],
    total_frames: int,
    duration_sec: float,
    pauses_sec: list[float],
    sfx_events: list[dict[str, Any]],
    sample_rate: int,
    vo_file: str | None,
    sfx_file: str | None,
    mode: str,
    sfx_start_after_sec: float = SFX_START_AFTER_SEC,
) -> dict[str, Any]:
    return {
        "version": "1.0.0",
        "fps": FPS,
        "width": VIDEO_WIDTH,
        "height": VIDEO_HEIGHT,
        "durationSec": round(duration_sec, 4),
        "durationInFrames": total_frames,
        "episode": {
            "id": episode.get("id", "episode"),
            "dayLabel": episode.get("dayLabel", "SCRIPTWISE"),
            "series": episode.get("series", "ScriptWise"),
            "handle": episode.get("handle", "@stackbyankaj"),
            "title": episode.get("title", "ScriptWise DSA Short"),
            "subtitle": episode.get("subtitle", ""),
            "target": episode.get("target"),
            "array": episode.get("array", []),
            "code": _normalize_code(episode.get("code")),
            "outroRecipients": episode.get("outroRecipients", []),
        },
        "audio": {
            "voFile": vo_file,
            "sfxFile": sfx_file,
            "sampleRate": sample_rate,
            "sfxStartAfterSec": sfx_start_after_sec,
            "mode": mode,
        },
        "pausesSec": pauses_sec,
        "sfxEvents": sfx_events,
        "steps": mapped_steps,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate Gemini TTS voiceover, auto-synced timeline.json, and post-3.5s SFX."
    )
    parser.add_argument("--episode", required=True, help="Path to episode JSON in queue/")
    parser.add_argument("--output-dir", default="public", help="Output directory (default: public)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Skip Gemini API call and generate silent preview vo.wav + synced sfx.wav + timeline.json",
    )
    parser.add_argument(
        "--timeline-only",
        action="store_true",
        help="Emit only timeline.json with voFile/sfxFile set to null (useful for committed fallback)",
    )
    parser.add_argument(
        "--voice",
        default=None,
        help="Gemini TTS voice name (defaults to TTS_VOICE env var, episode.voice, or Puck)",
    )
    parser.add_argument(
        "--atempo",
        type=float,
        default=None,
        help="Optional ffmpeg atempo speedup (defaults to TTS_ATEMPO env var or 1.06)",
    )
    args = parser.parse_args()

    episode_path = Path(args.episode)
    if not episode_path.exists():
        print(f"ERROR: Episode file not found: {episode_path}", file=sys.stderr)
        return 1

    raw_episode = json.loads(episode_path.read_text(encoding="utf-8"))
    episode = normalize_episode(raw_episode)
    steps: list[dict[str, Any]] = episode.get("steps") or []
    if not steps:
        print("ERROR: Episode JSON has no steps.", file=sys.stderr)
        return 1

    env_voice = os.environ.get("TTS_VOICE", "").strip()
    voice_name = (args.voice or env_voice or raw_episode.get("voice") or DEFAULT_VOICE_NAME).strip()
    env_atempo = os.environ.get("TTS_ATEMPO", "").strip()
    tts_atempo = float(
        args.atempo if args.atempo is not None else (env_atempo if env_atempo else DEFAULT_TTS_ATEMPO)
    )
    sfx_start_after_sec = max(
        SFX_START_AFTER_SEC, float(raw_episode.get("sfx_delay_sec") or SFX_START_AFTER_SEC)
    )

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    vo_path = output_dir / "vo.wav"
    sfx_path = output_dir / "sfx.wav"
    timeline_path = output_dir / "timeline.json"

    narration_script = "\n\n".join(
        (s.get("narration") or s.get("caption") or "").strip() for s in steps
    ).strip()

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if args.timeline_only:
        duration_sec = build_dry_run_duration(steps)
        pauses_sec: list[float] = []
        sample_rate = DEFAULT_SAMPLE_RATE
        mapped_steps, total_frames = map_steps_to_timeline(steps, duration_sec, pauses_sec, FPS)
        _, sfx_events = synthesize_sfx_track(
            mapped_steps, int(round(duration_sec * sample_rate)), sample_rate, sfx_start_after_sec
        )
        timeline = build_timeline_payload(
            episode=episode,
            mapped_steps=mapped_steps,
            total_frames=total_frames,
            duration_sec=duration_sec,
            pauses_sec=pauses_sec,
            sfx_events=sfx_events,
            sample_rate=sample_rate,
            vo_file=None,
            sfx_file=None,
            mode="none",
            sfx_start_after_sec=sfx_start_after_sec,
        )
        timeline_path.write_text(json.dumps(timeline, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"[SYNC] Wrote fallback timeline: {timeline_path} ({total_frames} frames / {duration_sec:.2f}s)", flush=True)
        return 0

    if args.dry_run:
        print(
            f"[SYNC] Dry-run mode (voice={voice_name}, atempo={tts_atempo:.2f}): "
            f"generating silent preview vo.wav and synthesized sfx.wav (after {sfx_start_after_sec}s).",
            flush=True,
        )
        sample_rate = DEFAULT_SAMPLE_RATE
        duration_sec = build_dry_run_duration(steps)
        vo_samples = np.zeros(int(round(duration_sec * sample_rate)), dtype=np.float32)
        write_wav_samples(vo_path, vo_samples, sample_rate)
        mode = "dry-run"
    else:
        if not api_key:
            print("ERROR: GEMINI_API_KEY env var is required (or pass --dry-run).", file=sys.stderr, flush=True)
            return 1
        print(
            f"[TTS] Generating Hinglish voiceover using {GEMINI_TTS_MODEL} "
            f"(voice={voice_name}, atempo={tts_atempo:.2f})...",
            flush=True,
        )
        wav_bytes, sample_rate = generate_tts_wav(
            script_text=narration_script,
            api_key=api_key,
            voice_name=voice_name,
        )
        vo_path.write_bytes(wav_bytes)
        apply_atempo(vo_path, tts_atempo)
        vo_samples, sample_rate = load_wav_samples(vo_path)
        duration_sec = len(vo_samples) / float(sample_rate)
        mode = "gemini-tts"

    pauses_sec = detect_speech_pauses(vo_samples, sample_rate)
    mapped_steps, total_frames = map_steps_to_timeline(steps, duration_sec, pauses_sec, FPS)
    sfx_samples, sfx_events = synthesize_sfx_track(
        mapped_steps=mapped_steps,
        total_samples=len(vo_samples),
        sample_rate=sample_rate,
        sfx_start_after_sec=sfx_start_after_sec,
    )
    write_wav_samples(sfx_path, sfx_samples, sample_rate)

    timeline = build_timeline_payload(
        episode=episode,
        mapped_steps=mapped_steps,
        total_frames=total_frames,
        duration_sec=duration_sec,
        pauses_sec=pauses_sec,
        sfx_events=sfx_events,
        sample_rate=sample_rate,
        vo_file="vo.wav",
        sfx_file="sfx.wav",
        mode=mode,
        sfx_start_after_sec=sfx_start_after_sec,
    )
    timeline_path.write_text(
        json.dumps(timeline, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print(
        f"[SYNC] Done ({mode}): {duration_sec:.2f}s | {total_frames} frames @ {FPS}fps | "
        f"{len(pauses_sec)} pauses | {len(sfx_events)} SFX events (all >= {sfx_start_after_sec}s)",
        flush=True,
    )
    print(f"[SYNC] Outputs: {vo_path}, {sfx_path}, {timeline_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
