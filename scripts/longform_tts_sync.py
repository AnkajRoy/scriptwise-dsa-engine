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
import re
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
DEFAULT_RETRY_DELAYS = (5, 15, 30, 60)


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
    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "text": f"{TTS_STYLE_PREFIX}\n\n{script_text}",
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
                raise RuntimeError(f"Gemini TTS response contained no audio data: {data}")

            if resp.status_code in (429, 500, 502, 503, 504) and attempt < len(DEFAULT_RETRY_DELAYS):
                retry_after = resp.headers.get("Retry-After")
                delay = (
                    float(retry_after)
                    if retry_after and retry_after.replace(".", "", 1).isdigit()
                    else float(DEFAULT_RETRY_DELAYS[attempt])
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


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate Rasalgethi TTS + synced timeline.json for one 16:9 long-form chapter."
    )
    parser.add_argument("--episode", required=True, help="Path to multi-chapter episode JSON")
    parser.add_argument("--chapter-index", type=int, required=True, help="0-based chapter index")
    parser.add_argument("--output-dir", default="public/longform", help="Output directory")
    parser.add_argument("--dry-run", action="store_true", help="Skip Gemini API call and create preview WAVs")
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
    if not (0 <= args.chapter_index < len(chapters)):
        print(
            f"ERROR: chapter-index {args.chapter_index} out of range (0..{len(chapters) - 1}).",
            file=sys.stderr,
            flush=True,
        )
        return 1

    chapter = chapters[args.chapter_index]
    chapter_title = str(chapter.get("title") or f"Chapter {args.chapter_index + 1}")
    chapter_id = str(chapter.get("id") or f"chapter_{args.chapter_index + 1}")
    chapter_code = _normalize_code(chapter.get("code") or episode.get("code"))
    steps = normalize_chapter_steps(chapter, args.chapter_index, len(chapters), episode)

    print(
        f"[LONGFORM-TTS] Using voice={LOCKED_VOICE_NAME} | lang={LOCKED_LANGUAGE} | "
        f"atempo={LOCKED_ATEMPO} | chapter={args.chapter_index + 1}/{len(chapters)} ({chapter_title})",
        flush=True,
    )

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    vo_path = out_dir / "vo.wav"
    sfx_path = out_dir / "sfx.wav"
    timeline_path = out_dir / "timeline.json"
    meta_path = out_dir / "meta.json"

    narration_script = "\n\n".join(
        (s.get("narration") or s.get("caption") or "").strip()
        for s in steps
        if (s.get("narration") or s.get("caption") or "").strip()
    )

    if args.dry_run:
        sample_rate = DEFAULT_SAMPLE_RATE
        duration_sec = build_dry_run_duration(steps)
        vo_samples = np.zeros(int(round(duration_sec * sample_rate)), dtype=np.float32)
        write_wav_samples(vo_path, vo_samples, sample_rate)
        mode = "dry-run"
    else:
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            print("ERROR: GEMINI_API_KEY env var is required (or pass --dry-run).", file=sys.stderr, flush=True)
            return 1
        wav_bytes, sample_rate = generate_tts_wav(narration_script, api_key)
        vo_path.write_bytes(wav_bytes)
        vo_samples, sample_rate = load_wav_samples(vo_path)
        duration_sec = len(vo_samples) / float(sample_rate)
        mode = "gemini-tts"

    pauses_sec = detect_speech_pauses(vo_samples, sample_rate)
    mapped_steps, total_frames = map_steps_to_timeline(steps, duration_sec, pauses_sec, FPS)
    # Keep first 3.5s of chapter 0 free of SFX; gentle transitions on later chapters.
    guard_sec = 3.5 if args.chapter_index == 0 else 0.0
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
            "index": args.chapter_index,
            "total": len(chapters),
            "id": chapter_id,
            "label": f"CHAPTER {args.chapter_index + 1:02d} / {len(chapters):02d}",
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
        },
        "pausesSec": pauses_sec,
        "steps": mapped_steps,
    }
    timeline_path.write_text(json.dumps(timeline, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    meta = {
        "chapterIndex": args.chapter_index,
        "paddedIndex": f"{args.chapter_index:02d}",
        "id": chapter_id,
        "title": chapter_title,
        "durationSec": round(total_frames / float(FPS), 4),
        "durationInFrames": total_frames,
        "fps": FPS,
    }
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(
        f"[LONGFORM-SYNC] Done chapter {args.chapter_index + 1}/{len(chapters)} ({mode}): "
        f"{duration_sec:.2f}s | {total_frames} frames @ {FPS}fps | {len(pauses_sec)} pauses",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
