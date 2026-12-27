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
GEMINI_VOICE_NAME = "Charon"
DEFAULT_RETRY_DELAYS = (5, 15, 30, 60)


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
                        "text": (
                            "Read the following Hinglish (50% Hindi, 50% English) "
                            "tech reel script with crisp, energetic, friendly pacing "
                            "and brief natural pauses between sentences.\n\n"
                            f"{script_text}"
                        )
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
) -> dict[str, Any]:
    return {
        "version": "1.0.0",
        "fps": FPS,
        "width": VIDEO_WIDTH,
        "height": VIDEO_HEIGHT,
        "durationSec": round(duration_sec, 4),
        "durationInFrames": total_frames,
        "episode": {
            "id": episode["id"],
            "dayLabel": episode["dayLabel"],
            "series": episode.get("series", "ScriptWise"),
            "handle": episode.get("handle", "@stackbyankaj"),
            "title": episode["title"],
            "subtitle": episode.get("subtitle", ""),
            "target": episode.get("target"),
            "array": episode.get("array", []),
            "code": episode.get("code", {"filename": "solution.py", "language": "python", "lines": []}),
            "outroRecipients": episode.get("outroRecipients", []),
        },
        "audio": {
            "voFile": vo_file,
            "sfxFile": sfx_file,
            "sampleRate": sample_rate,
            "sfxStartAfterSec": SFX_START_AFTER_SEC,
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
    parser.add_argument("--voice", default=GEMINI_VOICE_NAME, help="Gemini TTS voice name")
    args = parser.parse_args()

    episode_path = Path(args.episode)
    if not episode_path.exists():
        print(f"ERROR: Episode file not found: {episode_path}", file=sys.stderr)
        return 1

    episode = json.loads(episode_path.read_text(encoding="utf-8"))
    steps: list[dict[str, Any]] = episode.get("steps") or []
    if not steps:
        print("ERROR: Episode JSON has no steps.", file=sys.stderr)
        return 1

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
            mapped_steps, int(round(duration_sec * sample_rate)), sample_rate, SFX_START_AFTER_SEC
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
        )
        timeline_path.write_text(json.dumps(timeline, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"[SYNC] Wrote fallback timeline: {timeline_path} ({total_frames} frames / {duration_sec:.2f}s)")
        return 0

    if args.dry_run:
        print("[SYNC] Dry-run mode: generating silent preview vo.wav and synthesized sfx.wav (after 3.5s).")
        sample_rate = DEFAULT_SAMPLE_RATE
        duration_sec = build_dry_run_duration(steps)
        vo_samples = np.zeros(int(round(duration_sec * sample_rate)), dtype=np.float32)
        write_wav_samples(vo_path, vo_samples, sample_rate)
        mode = "dry-run"
    else:
        if not api_key:
            print("ERROR: GEMINI_API_KEY env var is required (or pass --dry-run).", file=sys.stderr)
            return 1
        print(f"[TTS] Generating Hinglish voiceover using {GEMINI_TTS_MODEL} (voice={args.voice})...")
        wav_bytes, sample_rate = generate_tts_wav(
            script_text=narration_script,
            api_key=api_key,
            voice_name=args.voice,
        )
        vo_path.write_bytes(wav_bytes)
        vo_samples, sample_rate = load_wav_samples(vo_path)
        duration_sec = len(vo_samples) / float(sample_rate)
        mode = "gemini-tts"

    pauses_sec = detect_speech_pauses(vo_samples, sample_rate)
    mapped_steps, total_frames = map_steps_to_timeline(steps, duration_sec, pauses_sec, FPS)
    sfx_samples, sfx_events = synthesize_sfx_track(
        mapped_steps=mapped_steps,
        total_samples=len(vo_samples),
        sample_rate=sample_rate,
        sfx_start_after_sec=SFX_START_AFTER_SEC,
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
    )
    timeline_path.write_text(
        json.dumps(timeline, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print(
        f"[SYNC] Done ({mode}): {duration_sec:.2f}s | {total_frames} frames @ {FPS}fps | "
        f"{len(pauses_sec)} pauses | {len(sfx_events)} SFX events (all >= {SFX_START_AFTER_SEC}s)"
    )
    print(f"[SYNC] Outputs: {vo_path}, {sfx_path}, {timeline_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
