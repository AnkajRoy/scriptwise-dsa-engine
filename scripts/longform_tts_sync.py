#!/usr/bin/env python3
"""Generate per-chapter Hinglish TTS (locked to Rasalgethi, hi-IN, atempo=1.0),
detect speech pauses, synthesize subtle SFX, and emit vo.wav, sfx.wav,
timeline.json, and meta.json for a single 1920x1080 long-form chapter.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import math
import os
import random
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
VIDEO_WIDTH = 1920
VIDEO_HEIGHT = 1080
DEFAULT_SAMPLE_RATE = 24000
GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"
LOCKED_VOICE_NAME = "Rasalgethi"
LOCKED_LANGUAGE = "hi-IN"
LOCKED_ATEMPO = 1.0
TTS_STYLE_PREFIX = (
    "Warm, confident, natural Indian male tech creator explaining to a friend, "
    "moderate brisk pace, clear Hinglish pronunciation, crisp energy:"
)
PAUSE_MARKER = "\n\n[long pause]\n\n"
PAUSE_INSTRUCTION = (
    "(Whenever you see [long pause], stay completely silent for about 1.2 seconds "
    "— do NOT speak the words 'long pause' aloud.)"
)
DEFAULT_RETRY_DELAYS = (6, 15, 30, 45, 60, 90)
STEP_BREATH_GAP_SEC = 0.35
TITLE_CARD_GAP_SEC = 0.60
FINAL_TAIL_PAD_SEC = 0.25
CHAPTER_API_DELAY_SEC = 2.0
SPLIT_WINDOW_TOLERANCE = 0.35  # ±35% around expected word-count cumulative position


def parse_sample_rate(mime_type: str, default: int = DEFAULT_SAMPLE_RATE) -> int:
    match = re.search(r"rate=(\d+)", mime_type or "")
    return int(match.group(1)) if match else default


def pcm_bytes_to_wav(pcm_bytes: bytes, sample_rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def generate_tts_wav(script_text: str, api_key: str) -> tuple[bytes, int]:
    """Call Gemini 2.5 Flash TTS locked to Rasalgethi (hi-IN, atempo=1.0) with 429 retry."""
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_TTS_MODEL}:generateContent"
    )
    prompt_text = (
        f"{TTS_STYLE_PREFIX}\n{PAUSE_INSTRUCTION}\n\n{script_text}"
        if "[long pause]" in script_text
        else f"{TTS_STYLE_PREFIX}\n\n{script_text}"
    )
    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "text": prompt_text,
                    }
                ]
            }
        ],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {
                        "voiceName": LOCKED_VOICE_NAME,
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
            resp = requests.post(url, headers=headers, json=payload, timeout=240)
            if resp.status_code == 200:
                data = resp.json()
                for cand in data.get("candidates") or []:
                    for part in (cand.get("content") or {}).get("parts") or []:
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
                last_error = RuntimeError(f"Gemini TTS response contained no audio data: {data}")
                if attempt < len(DEFAULT_RETRY_DELAYS):
                    delay = float(DEFAULT_RETRY_DELAYS[attempt]) + random.uniform(1.0, 4.0)
                    print(
                        f"[LONGFORM-TTS] Empty audio (finishReason OTHER?) on attempt {attempt + 1}. "
                        f"Retrying in {delay:.1f}s...",
                        file=sys.stderr,
                        flush=True,
                    )
                    time.sleep(delay)
                    continue
                raise last_error

            if resp.status_code == 429:
                body_lower = resp.text.lower()
                if "per day" in body_lower or "requestsperday" in body_lower or "free_tier_requests" in body_lower and "day" in body_lower:
                    raise RuntimeError(
                        f"Gemini TTS DAILY quota exhausted (HTTP 429 — retrying will not help until quota resets or billing is enabled): "
                        f"{resp.text[:500]}"
                    )

            if resp.status_code in (429, 500, 502, 503, 504) and attempt < len(DEFAULT_RETRY_DELAYS):
                retry_after = resp.headers.get("Retry-After")
                delay = (
                    float(retry_after)
                    if retry_after and retry_after.replace(".", "", 1).isdigit()
                    else float(DEFAULT_RETRY_DELAYS[attempt]) + random.uniform(0.5, 3.0)
                )
                print(
                    f"[LONGFORM-TTS] HTTP {resp.status_code} on attempt {attempt + 1}. "
                    f"Retrying in {delay:.1f}s...",
                    file=sys.stderr,
                    flush=True,
                )
                time.sleep(delay)
                continue

            raise RuntimeError(
                f"Gemini TTS error (HTTP {resp.status_code}): {resp.text[:500]}"
            )
        except requests.RequestException as exc:
            last_error = exc
            if attempt < len(DEFAULT_RETRY_DELAYS):
                delay = float(DEFAULT_RETRY_DELAYS[attempt])
                print(
                    f"[LONGFORM-TTS] Network error ({exc}) on attempt {attempt + 1}. "
                    f"Retrying in {delay:.1f}s...",
                    file=sys.stderr,
                    flush=True,
                )
                time.sleep(delay)
                continue
            raise RuntimeError(f"Gemini TTS network failure after retries: {exc}") from exc

    raise RuntimeError(f"Gemini TTS failed: {last_error}")


def load_wav_samples(wav_path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(wav_path), "rb") as wf:
        sample_rate = wf.getframerate()
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())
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
    clipped = np.clip(samples, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype("<i2")
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())


def wav_bytes_to_samples(wav_bytes: bytes) -> tuple[np.ndarray, int]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        sample_rate = wf.getframerate()
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())
    if sampwidth == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sampwidth == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sampwidth} bytes")
    if n_channels > 1:
        data = data.reshape(-1, n_channels).mean(axis=1)
    return data, sample_rate


def resample_if_needed(samples: np.ndarray, src_sr: int, target_sr: int) -> np.ndarray:
    if src_sr == target_sr or len(samples) == 0:
        return samples
    new_len = max(1, int(round(len(samples) * (target_sr / float(src_sr)))))
    x_old = np.linspace(0.0, 1.0, len(samples), endpoint=False)
    x_new = np.linspace(0.0, 1.0, new_len, endpoint=False)
    return np.interp(x_new, x_old, samples).astype(np.float32)


def trim_dead_silence(
    samples: np.ndarray,
    sample_rate: int,
    window_ms: float = 10.0,
    threshold_ratio: float = 0.03,
    min_threshold: float = 0.004,
    pad_head_ms: float = 60.0,
    pad_tail_ms: float = 110.0,
    fade_ms: float = 10.0,
) -> np.ndarray:
    """Gently trim only dead leading/trailing silence without clipping word endings."""
    if len(samples) == 0:
        return samples
    win = max(1, int(sample_rate * window_ms / 1000.0))
    n_wins = len(samples) // win
    if n_wins == 0:
        return samples

    rms = np.sqrt(np.mean(samples[: n_wins * win].reshape(n_wins, win) ** 2, axis=1))
    peak = float(np.percentile(rms, 95)) if np.any(rms > 0) else 0.0
    if peak <= 1e-6:
        return samples

    threshold = max(min_threshold, peak * threshold_ratio)
    active = np.flatnonzero(rms >= threshold)
    if len(active) == 0:
        return samples

    first_sample = int(active[0]) * win
    last_sample = min(len(samples), (int(active[-1]) + 1) * win)

    pad_head = int(round(sample_rate * pad_head_ms / 1000.0))
    pad_tail = int(round(sample_rate * pad_tail_ms / 1000.0))
    start = max(0, first_sample - pad_head)
    end = min(len(samples), last_sample + pad_tail)
    trimmed = samples[start:end].copy()

    fade_n = min(int(round(sample_rate * fade_ms / 1000.0)), len(trimmed) // 4)
    if fade_n > 1:
        trimmed[:fade_n] *= np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
        trimmed[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)
    return trimmed


def detect_speech_pauses(
    samples: np.ndarray,
    sample_rate: int,
    window_ms: float = 25.0,
    min_pause_ms: float = 160.0,
    threshold_ratio: float = 0.08,
) -> list[float]:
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
            if (i - run_start) >= min_windows and run_start > 2 and i < n_wins - 2:
                pauses.append(round(((run_start + i) / 2.0) * (window_ms / 1000.0), 4))
            run_start = None
    return pauses


def _normalize_code(raw_code: Any) -> dict[str, Any]:
    if isinstance(raw_code, dict):
        return {
            "filename": str(raw_code.get("filename") or "solution.py"),
            "language": str(raw_code.get("language") or "python"),
            "lines": [str(line) for line in (raw_code.get("lines") or [])],
        }
    if isinstance(raw_code, list):
        return {
            "filename": "solution.py",
            "language": "python",
            "lines": [str(line) for line in raw_code],
        }
    return {"filename": "solution.py", "language": "python", "lines": []}


def normalize_chapter_steps(
    chapter: dict[str, Any],
    chapter_index: int,
    total_chapters: int,
    episode: dict[str, Any],
) -> list[dict[str, Any]]:
    raw_steps = list(chapter.get("steps") or [])
    if not raw_steps:
        raise RuntimeError(f"Chapter {chapter_index} ('{chapter.get('title')}') has no steps.")

    chapter_code = _normalize_code(chapter.get("code") or episode.get("code"))
    steps: list[dict[str, Any]] = []

    for idx, raw_s in enumerate(raw_steps):
        s = dict(raw_s)
        sid = str(s.get("id") or f"ch{chapter_index + 1}_s{idx + 1}")
        kind = str(s.get("kind") or s.get("scene") or "visual")
        if kind not in ("title_card", "visual", "complexity", "summary", "outro"):
            kind = "complexity" if "complex" in kind else "visual"

        narration = str(s.get("narration") or s.get("caption") or "").strip()
        caption = str(s.get("caption") or narration or s.get("title") or "").strip()
        title = str(s.get("title") or chapter.get("title") or f"Chapter {chapter_index + 1}")
        phase_label = str(
            s.get("phaseLabel")
            or ("TITLE" if kind == "title_card" else "SUMMARY" if kind == "summary" else sid.replace("_", " ").upper())
        )
        step_code = _normalize_code(s["code"]) if s.get("code") is not None else None
        sfx = s.get("sfx")
        if sfx is None:
            if kind == "title_card":
                sfx = "whoosh"
            elif s.get("expressionTone") == "green":
                sfx = "match"
            elif kind == "complexity":
                sfx = "whoosh"
            else:
                sfx = "pop"

        normalized: dict[str, Any] = {
            "id": sid,
            "kind": kind,
            "phaseLabel": phase_label,
            "title": title,
            "subtitle": s.get("subtitle"),
            "caption": caption,
            "narration": narration,
            "weight": s.get("weight"),
            "sfx": sfx,
            "activeLines": list(s.get("activeLines") or []),
            "arrayTitle": s.get("arrayTitle"),
            "array": list(s["array"]) if s.get("array") is not None else None,
            "cellStates": dict(s.get("cellStates") or {}),
            "pointers": list(s.get("pointers") or []),
            "expressionBadge": s.get("expressionBadge") or s.get("badge"),
            "expressionTone": str(s.get("expressionTone") or "neutral"),
            "dpGrid": s.get("dpGrid"),
            "complexity": s.get("complexity"),
            "bullets": list(s.get("bullets") or []),
        }
        if step_code is not None:
            normalized["code"] = step_code
        steps.append(normalized)

    return steps


def map_steps_to_timeline(
    steps: list[dict[str, Any]],
    duration_sec: float,
    pauses_sec: list[float],
    fps: int = FPS,
) -> tuple[list[dict[str, Any]], int]:
    total_frames = max(1, int(round(duration_sec * fps)))
    weights: list[float] = []
    for s in steps:
        if s.get("weight") is not None and float(s["weight"]) > 0:
            weights.append(float(s["weight"]))
        else:
            words = len((s.get("narration") or s.get("caption") or "").split())
            weights.append(float(max(4, words)))
    total_weight = sum(weights)

    raw_bounds = [0.0]
    acc = 0.0
    for w in weights[:-1]:
        acc += w
        raw_bounds.append((acc / total_weight) * duration_sec)
    raw_bounds.append(duration_sec)

    snapped = [0.0]
    max_delta = min(0.85, max(0.35, duration_sec / max(1, len(steps)) * 0.25))
    used: set[int] = set()
    for i in range(1, len(raw_bounds) - 1):
        target = raw_bounds[i]
        best_idx = -1
        best_dist = max_delta
        for p_idx, p_time in enumerate(pauses_sec):
            if p_idx in used or p_time <= snapped[-1] + 0.4 or p_time >= duration_sec - 0.4:
                continue
            d = abs(p_time - target)
            if d < best_dist:
                best_dist = d
                best_idx = p_idx
        if best_idx >= 0:
            used.add(best_idx)
            snapped.append(pauses_sec[best_idx])
        else:
            snapped.append(max(snapped[-1] + 0.4, target))
    snapped.append(duration_sec)

    frame_bounds = [0]
    for i in range(1, len(snapped) - 1):
        f = int(round(snapped[i] * fps))
        remaining = len(snapped) - 1 - i
        f = max(frame_bounds[-1] + 1, min(total_frames - remaining, f))
        frame_bounds.append(f)
    frame_bounds.append(total_frames)

    mapped: list[dict[str, Any]] = []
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
        mapped.append(entry)
    return mapped, total_frames


def _synth_pop(sr: int) -> np.ndarray:
    d = 0.08
    n = int(sr * d)
    t = np.linspace(0.0, d, n, endpoint=False)
    phase = 2.0 * np.pi * np.cumsum(np.linspace(600.0, 240.0, n)) / sr
    env = np.exp(-t * 42.0) * np.sin(np.pi * np.minimum(1.0, t / 0.008) * 0.5)
    return (0.24 * np.sin(phase) * env).astype(np.float32)


def _synth_whoosh(sr: int) -> np.ndarray:
    d = 0.28
    n = int(sr * d)
    rng = np.random.default_rng(7)
    noise = rng.normal(0.0, 1.0, n).astype(np.float32)
    k = max(5, int(sr * 0.0014))
    smooth = np.convolve(noise, np.ones(k, dtype=np.float32) / k, mode="same")
    env = np.hanning(n).astype(np.float32) ** 1.4
    return (0.18 * smooth * env).astype(np.float32)


def _synth_match(sr: int) -> np.ndarray:
    d = 0.34
    n = int(sr * d)
    t = np.linspace(0.0, d, n, endpoint=False)
    env1 = np.exp(-t * 9.5)
    env2 = np.where(t >= 0.06, np.exp(-(t - 0.06) * 10.5), 0.0)
    return (
        0.16
        * (
            np.sin(2.0 * np.pi * 523.25 * t) * env1
            + np.sin(2.0 * np.pi * 659.25 * np.maximum(0.0, t - 0.06)) * env2
        )
    ).astype(np.float32)


def synthesize_sfx(
    mapped_steps: list[dict[str, Any]],
    total_samples: int,
    sample_rate: int,
    guard_sec: float,
) -> np.ndarray:
    track = np.zeros(total_samples, dtype=np.float32)
    guard_sample = int(math.ceil(guard_sec * sample_rate))
    bank = {
        "pop": _synth_pop(sample_rate),
        "whoosh": _synth_whoosh(sample_rate),
        "match": _synth_match(sample_rate),
    }
    for s in mapped_steps:
        kind = s.get("sfx")
        if kind not in bank:
            continue
        start_sec = float(s["startSec"])
        if start_sec < guard_sec:
            continue
        idx = max(guard_sample, int(round(start_sec * sample_rate)))
        if idx >= total_samples:
            continue
        snd = bank[kind]
        end_idx = min(total_samples, idx + len(snd))
        track[idx:end_idx] += snd[: end_idx - idx]
    if guard_sample > 0:
        track[: min(guard_sample, total_samples)] = 0.0
    return np.clip(track, -1.0, 1.0)


def build_dry_run_duration(steps: list[dict[str, Any]]) -> float:
    total_words = sum(
        len((s.get("narration") or s.get("caption") or "").split()) for s in steps
    )
    return round(max(8.0, total_words / 2.5 + len(steps) * 0.4), 2)


_SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9]+(?:\.[0-9]+)?)")
_SILENCE_END_RE = re.compile(
    r"silence_end:\s*([0-9]+(?:\.[0-9]+)?)\s*\|\s*silence_duration:\s*([0-9]+(?:\.[0-9]+)?)"
)


def detect_silences_ffmpeg(
    wav_path: Path,
    total_duration: float,
    min_splits: int,
) -> tuple[list[dict[str, float]], str]:
    """Run ffmpeg silencedetect with adaptive thresholds to find inter-step pause gaps."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg is required on PATH for silencedetect chapter splitting.")

    passes = [
        ("-35dB", 0.45),
        ("-35dB", 0.30),
        ("-32dB", 0.25),
        ("-28dB", 0.18),
    ]
    best_silences: list[dict[str, float]] = []
    used_spec = f"noise={passes[0][0]}:d={passes[0][1]}"

    for noise_db, min_dur in passes:
        spec = f"noise={noise_db}:d={min_dur}"
        cmd = [
            ffmpeg_bin,
            "-hide_banner",
            "-nostats",
            "-i",
            str(wav_path),
            "-af",
            f"silencedetect={spec}",
            "-f",
            "null",
            "-",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        stderr = proc.stderr or ""

        silences: list[dict[str, float]] = []
        current_start: float | None = None
        for line in stderr.splitlines():
            m_start = _SILENCE_START_RE.search(line)
            if m_start:
                current_start = float(m_start.group(1))
                continue
            m_end = _SILENCE_END_RE.search(line)
            if m_end:
                end_t = float(m_end.group(1))
                dur_t = float(m_end.group(2))
                start_t = current_start if current_start is not None else max(0.0, end_t - dur_t)
                current_start = None
                # Ignore dead leading or trailing silence at file edges.
                if start_t <= 0.15 or end_t >= total_duration - 0.15:
                    continue
                mid_t = (start_t + end_t) / 2.0
                silences.append(
                    {
                        "start": start_t,
                        "end": end_t,
                        "duration": dur_t,
                        "mid": mid_t,
                    }
                )

        if len(silences) >= len(best_silences):
            best_silences = silences
            used_spec = spec
        if len(silences) >= min_splits:
            return silences, spec

    return best_silences, used_spec


def select_split_points(
    silences: list[dict[str, float]],
    word_counts: list[int],
    total_duration: float,
    tolerance: float = SPLIT_WINDOW_TOLERANCE,
) -> list[dict[str, Any]]:
    """Select N-1 strictly increasing split points choosing the longest detected
    ffmpeg silence gap inside ±35% of each step's expected word-count cumulative position.

    Uses exact DP over (boundary_idx, silence_idx) so picking a long gap early never
    starves later boundaries. Never uses blind proportional slicing when silences exist.
    """
    n_steps = len(word_counts)
    n_splits = n_steps - 1
    if n_splits <= 0:
        return []

    safe_counts = [max(1, int(w)) for w in word_counts]
    total_words = float(sum(safe_counts))
    targets: list[float] = []
    windows: list[tuple[float, float]] = []
    cum = 0.0
    for b in range(n_splits):
        cum += safe_counts[b]
        t = (cum / total_words) * total_duration
        targets.append(t)
        lo = max(0.25, t * (1.0 - tolerance))
        hi = min(total_duration - 0.25, t * (1.0 + tolerance))
        windows.append((lo, hi))

    m = len(silences)
    # Score tuple: (in_window_count, total_silence_dur_rounded, -total_norm_dist)
    # First try exact DP strictly inside each boundary's ±35% window.
    window_cands: list[list[int]] = []
    for lo, hi in windows:
        cands = [i for i, s in enumerate(silences) if lo <= s["mid"] <= hi]
        window_cands.append(cands)

    def _dp_select(cand_lists: list[list[int]], require_all_in_window: bool) -> list[int | None] | None:
        # dp[b][ci] = best score tuple ending at silence index sil_idx for boundary b
        neg_inf = (-1, -1.0, -1e9)
        dp: list[dict[int, tuple[tuple[int, float, float], int | None]]] = []
        for b in range(n_splits):
            layer: dict[int, tuple[tuple[int, float, float], int | None]] = {}
            target = targets[b]
            lo, hi = windows[b]
            for s_idx in cand_lists[b]:
                s = silences[s_idx]
                in_win = 1 if (lo <= s["mid"] <= hi) else 0
                if require_all_in_window and not in_win:
                    continue
                norm_dist = abs(s["mid"] - target) / max(1.0, target)
                local_dur = s["duration"] if in_win else 0.0
                if b == 0:
                    layer[s_idx] = ((in_win, round(local_dur, 4), -norm_dist), None)
                else:
                    best_score = neg_inf
                    best_prev: int | None = None
                    for prev_idx, (prev_score, _) in dp[b - 1].items():
                        if silences[prev_idx]["mid"] + 0.35 >= s["mid"]:
                            continue
                        cand_score = (
                            prev_score[0] + in_win,
                            round(prev_score[1] + local_dur, 4),
                            prev_score[2] - norm_dist,
                        )
                        if cand_score > best_score:
                            best_score = cand_score
                            best_prev = prev_idx
                    if best_prev is not None:
                        layer[s_idx] = (best_score, best_prev)
            if not layer:
                return None
            dp.append(layer)

        # Backtrack best overall
        last_idx = max(dp[-1], key=lambda k: dp[-1][k][0])
        chosen: list[int | None] = [None] * n_splits
        cur: int | None = last_idx
        for b in range(n_splits - 1, -1, -1):
            chosen[b] = cur
            assert cur is not None
            cur = dp[b][cur][1]
        return chosen

    chosen_indices: list[int | None] | None = None
    if all(window_cands):
        chosen_indices = _dp_select(window_cands, require_all_in_window=True)

    # Relaxed DP if any boundary had no silence inside ±35% (maximizes in-window count first!)
    if chosen_indices is None and m >= n_splits:
        all_idxs = list(range(m))
        chosen_indices = _dp_select([all_idxs for _ in range(n_splits)], require_all_in_window=False)

    results: list[dict[str, Any]] = []
    used_set: set[int] = set()
    prev_mid = 0.0
    for b in range(n_splits):
        target = targets[b]
        lo, hi = windows[b]
        s_idx = chosen_indices[b] if chosen_indices is not None else None
        if s_idx is not None:
            s = silences[s_idx]
            used_set.add(s_idx)
            in_win = lo <= s["mid"] <= hi
            if in_win and s["duration"] >= 0.65:
                conf = "HIGH"
            elif in_win and s["duration"] >= 0.35:
                conf = "MEDIUM"
            elif in_win:
                conf = "LOW (short gap)"
            else:
                conf = "LOW (nearest silence)"
            dev_pct = ((s["mid"] - target) / max(0.1, target)) * 100.0
            results.append(
                {
                    "splitSec": round(s["mid"], 4),
                    "expectedSec": round(target, 4),
                    "windowLo": round(lo, 4),
                    "windowHi": round(hi, 4),
                    "silenceDurSec": round(s["duration"], 4),
                    "deviationPct": round(dev_pct, 1),
                    "inWindow": in_win,
                    "confidence": conf,
                }
            )
            prev_mid = s["mid"]
        else:
            # Rare fallback: pick nearest unused silence strictly after prev_mid, else target.
            avail = [
                (i, s)
                for i, s in enumerate(silences)
                if i not in used_set and s["mid"] > prev_mid + 0.35
            ]
            if avail:
                best_i, best_s = min(avail, key=lambda pair: abs(pair[1]["mid"] - target))
                used_set.add(best_i)
                dev_pct = ((best_s["mid"] - target) / max(0.1, target)) * 100.0
                results.append(
                    {
                        "splitSec": round(best_s["mid"], 4),
                        "expectedSec": round(target, 4),
                        "windowLo": round(lo, 4),
                        "windowHi": round(hi, 4),
                        "silenceDurSec": round(best_s["duration"], 4),
                        "deviationPct": round(dev_pct, 1),
                        "inWindow": lo <= best_s["mid"] <= hi,
                        "confidence": "LOW (nearest silence)",
                    }
                )
                prev_mid = best_s["mid"]
            else:
                est = max(prev_mid + 0.5, min(total_duration - 0.5 * (n_splits - b), target))
                results.append(
                    {
                        "splitSec": round(est, 4),
                        "expectedSec": round(target, 4),
                        "windowLo": round(lo, 4),
                        "windowHi": round(hi, 4),
                        "silenceDurSec": 0.0,
                        "deviationPct": round(((est - target) / max(0.1, target)) * 100.0, 1),
                        "inWindow": True,
                        "confidence": "FALLBACK (no silence detected)",
                    }
                )
                prev_mid = est

    return results


def _build_dry_run_chapter_samples(
    steps: list[dict[str, Any]],
    sample_rate: int = DEFAULT_SAMPLE_RATE,
) -> np.ndarray:
    """Synthesize distinct tone bursts separated by 1.1s silence gaps so dry-run tests
    exercise the exact ffmpeg silencedetect splitting code path end-to-end.
    """
    chunks: list[np.ndarray] = []
    for i, step in enumerate(steps):
        text = (step.get("narration") or step.get("caption") or "").strip()
        words = max(4, len(text.split()))
        speech_dur = max(1.8, words / 2.5)
        n = int(round(speech_dur * sample_rate))
        t = np.linspace(0.0, speech_dur, n, endpoint=False)
        # Gentle speech-like tone burst (220Hz harmonic) so ffmpeg silencedetect sees speech vs silence.
        tone = (0.20 * np.sin(2.0 * np.pi * (210.0 + i * 18.0) * t)).astype(np.float32)
        fade = min(int(0.05 * sample_rate), n // 4)
        if fade > 1:
            tone[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
            tone[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
        chunks.append(tone)
        if i < len(steps) - 1:
            chunks.append(np.zeros(int(round(1.10 * sample_rate)), dtype=np.float32))
    return np.concatenate(chunks) if chunks else np.zeros(sample_rate, dtype=np.float32)


def generate_single_chapter(
    episode: dict[str, Any],
    chapter_index: int,
    out_dir: Path,
    api_key: str,
    dry_run: bool,
    force_tts: bool = False,
) -> tuple[dict[str, Any], int]:
    """Generate (or reuse cached) 1 full chapter WAV via a single Gemini TTS call,
    split it into per-step WAVs using ffmpeg silencedetect within ±35% word-count windows,
    trim dead edges, re-add exact 0.35s / 0.60s gaps, and emit synced artifacts.

    Returns (chapter_meta, api_calls_made).
    """
    chapters = episode.get("chapters") or []
    chapter = chapters[chapter_index]
    chapter_title = str(chapter.get("title") or f"Chapter {chapter_index + 1}")
    chapter_id = str(chapter.get("id") or f"chapter_{chapter_index + 1}")
    chapter_code = _normalize_code(chapter.get("code") or episode.get("code"))
    steps = normalize_chapter_steps(chapter, chapter_index, len(chapters), episode)

    print(
        f"[LONGFORM-TTS] Using voice={LOCKED_VOICE_NAME} | lang={LOCKED_LANGUAGE} | "
        f"atempo={LOCKED_ATEMPO} | mode=1-call-per-chapter | "
        f"gaps=(step={STEP_BREATH_GAP_SEC:.2f}s, title_card={TITLE_CARD_GAP_SEC:.2f}s) | "
        f"chapter={chapter_index + 1}/{len(chapters)} ({chapter_title})",
        flush=True,
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    steps_dir = out_dir / "steps"
    steps_dir.mkdir(parents=True, exist_ok=True)
    full_raw_path = out_dir / "full_raw.wav"
    vo_path = out_dir / "vo.wav"
    sfx_path = out_dir / "sfx.wav"
    timeline_path = out_dir / "timeline.json"
    meta_path = out_dir / "meta.json"

    step_texts = [
        (s.get("narration") or s.get("caption") or "").strip() for s in steps
    ]
    word_counts = [max(1, len(t.split())) for t in step_texts]
    combined_script = PAUSE_MARKER.join(t for t in step_texts if t)

    api_calls_made = 0
    if dry_run:
        sample_rate = DEFAULT_SAMPLE_RATE
        full_samples = _build_dry_run_chapter_samples(steps, sample_rate)
        write_wav_samples(full_raw_path, full_samples, sample_rate)
        mode = "dry-run"
        cache_status = "dry-run"
    elif full_raw_path.exists() and full_raw_path.stat().st_size > 1024 and not force_tts:
        full_samples, sample_rate = load_wav_samples(full_raw_path)
        mode = "gemini-tts"
        cache_status = "cached"
        print(
            f"[LONGFORM-TTS]   REUSED cached full_raw.wav ({len(full_samples) / float(sample_rate):.2f}s) "
            "— 0 Gemini API calls used!",
            flush=True,
        )
    else:
        wav_bytes, _ = generate_tts_wav(combined_script, api_key)
        api_calls_made = 1
        full_raw_path.write_bytes(wav_bytes)
        full_samples, sample_rate = load_wav_samples(full_raw_path)
        mode = "gemini-tts"
        cache_status = "fresh"
        print(
            f"[LONGFORM-TTS]   Saved full_raw.wav ({len(full_samples) / float(sample_rate):.2f}s, "
            f"{sample_rate} Hz) using 1 Gemini TTS call.",
            flush=True,
        )

    full_duration_sec = len(full_samples) / float(sample_rate)
    silences, used_filter = detect_silences_ffmpeg(
        full_raw_path, full_duration_sec, max(0, len(steps) - 1)
    )
    splits = select_split_points(silences, word_counts, full_duration_sec, SPLIT_WINDOW_TOLERANCE)
    print(
        f"[LONGFORM-SPLIT] ffmpeg silencedetect ({used_filter}): found {len(silences)} internal silence(s), "
        f"needed {max(0, len(steps) - 1)} split(s).",
        flush=True,
    )

    # Convert split midpoints to sample boundaries.
    cut_samples = [0]
    for sp in splits:
        s_idx = int(round(sp["splitSec"] * sample_rate))
        s_idx = max(cut_samples[-1] + 1, min(len(full_samples) - 1, s_idx))
        cut_samples.append(s_idx)
    cut_samples.append(len(full_samples))

    chunks: list[np.ndarray] = []
    step_spans: list[tuple[int, int]] = []
    cursor_sample = 0
    split_diagnostics: list[dict[str, Any]] = []

    for i, step in enumerate(steps):
        is_last = i == len(steps) - 1
        raw_slice = full_samples[cut_samples[i] : cut_samples[i + 1]]
        raw_slice_sec = len(raw_slice) / float(sample_rate)
        trimmed_slice = trim_dead_silence(raw_slice, sample_rate)
        trimmed_sec = len(trimmed_slice) / float(sample_rate)

        step_wav_path = steps_dir / f"step_{i + 1:02d}.wav"
        write_wav_samples(step_wav_path, trimmed_slice, sample_rate)

        gap_sec = (
            FINAL_TAIL_PAD_SEC
            if is_last
            else (TITLE_CARD_GAP_SEC if step.get("kind") == "title_card" else STEP_BREATH_GAP_SEC)
        )
        gap_samples = np.zeros(int(round(gap_sec * sample_rate)), dtype=np.float32)

        step_start = cursor_sample
        chunks.append(trimmed_slice)
        cursor_sample += len(trimmed_slice)
        chunks.append(gap_samples)
        cursor_sample += len(gap_samples)
        step_end = cursor_sample
        step_spans.append((step_start, step_end))

        if i < len(splits):
            sp = splits[i]
            diag = {
                "step": i + 1,
                "id": step["id"],
                "kind": step["kind"],
                "words": word_counts[i],
                "rawSliceSec": round(raw_slice_sec, 3),
                "trimmedSec": round(trimmed_sec, 3),
                "gapAfterSec": gap_sec,
                **sp,
            }
            print(
                f"[LONGFORM-SPLIT]   step {i + 1}/{len(steps)} ({step['kind']}, {word_counts[i]}w): "
                f"raw={raw_slice_sec:.2f}s -> trimmed={trimmed_sec:.2f}s + gap={gap_sec:.2f}s | "
                f"split@{sp['splitSec']:.2f}s (exp={sp['expectedSec']:.2f}s, dev={sp['deviationPct']:+.1f}%, "
                f"sil={sp['silenceDurSec']:.2f}s) | confidence={sp['confidence']}",
                flush=True,
            )
        else:
            diag = {
                "step": i + 1,
                "id": step["id"],
                "kind": step["kind"],
                "words": word_counts[i],
                "rawSliceSec": round(raw_slice_sec, 3),
                "trimmedSec": round(trimmed_sec, 3),
                "gapAfterSec": gap_sec,
                "confidence": "END",
            }
            print(
                f"[LONGFORM-SPLIT]   step {i + 1}/{len(steps)} ({step['kind']}, {word_counts[i]}w): "
                f"raw={raw_slice_sec:.2f}s -> trimmed={trimmed_sec:.2f}s + tail={gap_sec:.2f}s | END",
                flush=True,
            )
        split_diagnostics.append(diag)

    vo_samples = np.concatenate(chunks) if chunks else np.zeros(sample_rate, dtype=np.float32)
    write_wav_samples(vo_path, vo_samples, sample_rate)
    duration_sec = len(vo_samples) / float(sample_rate)
    total_frames = max(len(steps), int(round(duration_sec * FPS)))

    frame_bounds = [0]
    for i in range(len(step_spans) - 1):
        end_sec = step_spans[i][1] / float(sample_rate)
        f = int(round(end_sec * FPS))
        remaining = len(step_spans) - 1 - i
        f = max(frame_bounds[-1] + 1, min(total_frames - remaining, f))
        frame_bounds.append(f)
    frame_bounds.append(total_frames)

    mapped_steps: list[dict[str, Any]] = []
    for i, step in enumerate(steps):
        sf = frame_bounds[i]
        ef = frame_bounds[i + 1]
        entry = dict(step)
        entry["startFrame"] = sf
        entry["endFrame"] = ef
        entry["durationInFrames"] = ef - sf
        entry["startSec"] = round(sf / float(FPS), 4)
        entry["endSec"] = round(ef / float(FPS), 4)
        entry["splitConfidence"] = split_diagnostics[i]["confidence"]
        entry["trimmedDurSec"] = split_diagnostics[i]["trimmedSec"]
        entry["gapAfterSec"] = split_diagnostics[i]["gapAfterSec"]
        mapped_steps.append(entry)

    pauses_sec = detect_speech_pauses(vo_samples, sample_rate)
    # Keep first 3.5s of chapter 0 free of SFX; gentle transitions on later chapters.
    guard_sec = 3.5 if chapter_index == 0 else 0.0
    sfx_samples = synthesize_sfx(mapped_steps, len(vo_samples), sample_rate, guard_sec)
    write_wav_samples(sfx_path, sfx_samples, sample_rate)

    timeline = {
        "version": "1.0.0",
        "fps": FPS,
        "width": VIDEO_WIDTH,
        "height": VIDEO_HEIGHT,
        "durationSec": round(duration_sec, 4),
        "durationInFrames": total_frames,
        "episode": {
            "id": str(episode.get("id") or "longform_episode"),
            "series": str(episode.get("series") or "ScriptWise"),
            "handle": str(episode.get("handle") or "@stackbyankaj"),
            "title": str(episode.get("title") or "ScriptWise Longform"),
            "subtitle": str(episode.get("subtitle") or ""),
        },
        "chapter": {
            "index": chapter_index,
            "total": len(chapters),
            "id": chapter_id,
            "label": f"CHAPTER {chapter_index + 1:02d} / {len(chapters):02d}",
            "title": chapter_title,
            "subtitle": str(chapter.get("subtitle") or ""),
            "code": chapter_code,
        },
        "audio": {
            "voFile": "longform/vo.wav",
            "sfxFile": "longform/sfx.wav",
            "sampleRate": sample_rate,
            "voice": LOCKED_VOICE_NAME,
            "language": LOCKED_LANGUAGE,
            "atempo": LOCKED_ATEMPO,
            "mode": mode,
            "ttsStrategy": "1-call-per-chapter-silencedetect",
            "cacheStatus": cache_status,
            "silencedetectFilter": used_filter,
        },
        "pausesSec": pauses_sec,
        "splitDiagnostics": split_diagnostics,
        "steps": mapped_steps,
    }
    timeline_path.write_text(json.dumps(timeline, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    meta = {
        "chapterIndex": chapter_index,
        "paddedIndex": f"{chapter_index:02d}",
        "id": chapter_id,
        "title": chapter_title,
        "durationSec": round(total_frames / float(FPS), 4),
        "durationInFrames": total_frames,
        "fps": FPS,
        "apiCallsUsed": api_calls_made,
        "cacheStatus": cache_status,
        "confidences": [d["confidence"] for d in split_diagnostics if d["confidence"] != "END"],
    }
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(
        f"[LONGFORM-SYNC] Done chapter {chapter_index + 1}/{len(chapters)} ({mode}/{cache_status}, "
        f"api_calls={api_calls_made}): {duration_sec:.2f}s | {total_frames} frames @ {FPS}fps",
        flush=True,
    )
    return meta, api_calls_made


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate 1-call-per-chapter Rasalgethi TTS + silencedetect step split for 16:9 long-form."
    )
    parser.add_argument("--episode", required=True, help="Path to multi-chapter episode JSON")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--chapter-index", type=int, help="0-based chapter index")
    group.add_argument(
        "--all-chapters",
        action="store_true",
        help="Sequentially generate all chapters (1 API call each) into <output-dir>/chapter_XX/",
    )
    parser.add_argument("--output-dir", default="public/longform", help="Output directory")
    parser.add_argument("--dry-run", action="store_true", help="Skip Gemini API call and create preview WAVs")
    parser.add_argument("--force-tts", action="store_true", help="Ignore cached full_raw.wav files")
    args = parser.parse_args()

    ep_path = Path(args.episode)
    if not ep_path.exists():
        print(f"ERROR: Episode file not found: {ep_path}", file=sys.stderr, flush=True)
        return 1

    episode = json.loads(ep_path.read_text(encoding="utf-8"))
    chapters = episode.get("chapters") or []
    if not chapters:
        print("ERROR: Episode JSON has no 'chapters' array.", file=sys.stderr, flush=True)
        return 1

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not args.dry_run and not api_key:
        # Allow pure cache reuse without GEMINI_API_KEY if every chapter already has full_raw.wav.
        out_root = Path(args.output_dir)
        all_cached = (
            all((out_root / f"chapter_{i:02d}" / "full_raw.wav").exists() for i in range(len(chapters)))
            if args.all_chapters
            else (out_root / "full_raw.wav").exists()
        )
        if not all_cached or args.force_tts:
            print("ERROR: GEMINI_API_KEY env var is required (or pass --dry-run).", file=sys.stderr, flush=True)
            return 1

    out_root = Path(args.output_dir)
    if args.all_chapters:
        out_root.mkdir(parents=True, exist_ok=True)
        manifest: list[dict[str, Any]] = []
        total_api_calls = 0
        for idx in range(len(chapters)):
            chapter_dir = out_root / f"chapter_{idx:02d}"
            needs_call = args.dry_run or args.force_tts or not (chapter_dir / "full_raw.wav").exists()
            if not args.dry_run and needs_call and total_api_calls > 0 and CHAPTER_API_DELAY_SEC > 0:
                print(
                    f"[LONGFORM-TTS] Cooling down {CHAPTER_API_DELAY_SEC:.1f}s before chapter {idx + 1}/{len(chapters)}...",
                    flush=True,
                )
                time.sleep(CHAPTER_API_DELAY_SEC)
            meta, calls = generate_single_chapter(
                episode, idx, chapter_dir, api_key, args.dry_run, args.force_tts
            )
            total_api_calls += calls
            manifest.append(meta)
        (out_root / "manifest.json").write_text(
            json.dumps(
                {
                    "episodeId": str(episode.get("id") or "longform_episode"),
                    "totalChapters": len(manifest),
                    "totalApiCalls": total_api_calls,
                    "ttsStrategy": "1-call-per-chapter-silencedetect",
                    "voice": LOCKED_VOICE_NAME,
                    "language": LOCKED_LANGUAGE,
                    "atempo": LOCKED_ATEMPO,
                    "chapters": manifest,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        print(
            f"[LONGFORM-TTS] Sequential prepare-tts finished for all {len(manifest)} chapter(s) "
            f"(Total Gemini TTS API calls used: {total_api_calls}) -> {out_root}",
            flush=True,
        )
        return 0

    if not (0 <= args.chapter_index < len(chapters)):
        print(
            f"ERROR: chapter-index {args.chapter_index} out of range (0..{len(chapters) - 1}).",
            file=sys.stderr,
            flush=True,
        )
        return 1

    generate_single_chapter(episode, args.chapter_index, out_root, api_key, args.dry_run, args.force_tts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
