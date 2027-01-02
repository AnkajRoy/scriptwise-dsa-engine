#!/usr/bin/env python3
"""Generate Hinglish voiceover via Gemini 2.5 Flash TTS, detect speech pauses,
synthesize UI SFX strictly after 3.5s, and emit public/vo.wav, public/sfx.wav,
and public/timeline.json with zero audio/visual sync drift.
"""

from __future__ import annotations

import argparse
import base64
import difflib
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
WHISPER_SAMPLE_RATE = 16000
SFX_START_AFTER_SEC = 3.5
GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"
DEFAULT_VOICE_NAME = "Rasalgethi"
GEMINI_VOICE_NAME = "Rasalgethi"
DEFAULT_TTS_ATEMPO = 1.0
TTS_STYLE_PREFIX = (
    "Warm, confident, natural Indian male tech creator explaining to a friend, "
    "moderate brisk pace, clear Hinglish pronunciation, crisp energy:"
)
DEFAULT_RETRY_DELAYS = (5, 15, 30, 60)
PAUSE_MARKER = "\n\n...\n\n"
DEFAULT_SYNC_MODE = "whisper"
DEFAULT_WHISPER_MODEL = "base"
DEFAULT_WHISPER_LANGUAGE = "en"
PER_STEP_SILENCE_PAD_SEC = 0.25
PER_STEP_DEFAULT_DELAY_SEC = 21.0
MIN_CONTENT_STEP_SEC = 2.2
MAX_OUTRO_SEC = 7.0
MAX_OUTRO_RATIO = 0.22
MAX_ANCHOR_DEVIATION_SEC = 3.5
TRANSITION_CUT_CUSHION_SEC = 0.22
SPLIT_WINDOW_TOLERANCE = 0.35


def normalize_narration_for_tts(text: str) -> str:
    """Sanitize math/Big-O notation and raw code symbols so Gemini TTS pronounces them cleanly."""
    if not text:
        return ""
    s = str(text)
    # Big-O notation replacements (longest/most specific first)
    big_o_rules = [
        (r"\bO\s*\(\s*n\s*(?:\^?\s*2|²)\s*\)", "O of n squared"),
        (r"\bO\s*\(\s*n\s*(?:\^?\s*3|³)\s*\)", "O of n cubed"),
        (r"\bO\s*\(\s*n\s*[\*×·x]?\s*log\s*n\s*\)", "O of n log n"),
        (r"\bO\s*\(\s*log\s*n\s*\)", "O of log n"),
        (r"\bO\s*\(\s*2\s*(?:\^?\s*n|ⁿ)\s*\)", "O of 2 to the power n"),
        (r"\bO\s*\(\s*m\s*[\*×·x]\s*n\s*\)", "O of m times n"),
        (r"\bO\s*\(\s*n\s*\+\s*m\s*\)", "O of n plus m"),
        (r"\bO\s*\(\s*V\s*\+\s*E\s*\)", "O of V plus E"),
        (r"\bO\s*\(\s*n\s*\)", "O of n"),
        (r"\bO\s*\(\s*m\s*\)", "O of m"),
        (r"\bO\s*\(\s*k\s*\)", "O of k"),
        (r"\bO\s*\(\s*1\s*\)", "O of 1"),
    ]
    for pattern, repl in big_o_rules:
        s = re.sub(pattern, repl, s, flags=re.IGNORECASE)

    # Raw code / comparison symbols (multi-char first)
    symbol_rules = [
        ("->", " to "),
        ("→", " to "),
        ("==", " equals "),
        ("!=", " not equal to "),
        ("≠", " not equal to "),
        ("<=", " less than or equal to "),
        ("≤", " less than or equal to "),
        (">=", " greater than or equal to "),
        ("≥", " greater than or equal to "),
        ("<", " less than "),
        (">", " greater than "),
    ]
    for sym, spoken in symbol_rules:
        s = s.replace(sym, spoken)

    # Collapse horizontal whitespace while keeping paragraph breaks
    s = re.sub(r"[ \t]{2,}", " ", s)
    return s.strip()


def apply_atempo(wav_path: Path, tempo: float) -> None:
    """Apply optional ffmpeg atempo adjustment to WAV in-place (no-op at 1.0)."""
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


def normalize_loudness_wav(wav_path: Path, target_lufs: float = -14.0, true_peak_db: float = -1.5) -> None:
    """Normalize WAV loudness to target_lufs (-14 LUFS) with -1.5 dBTP ceiling via ffmpeg loudnorm."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin or not wav_path.exists():
        return
    tmp_path = wav_path.with_name(f"{wav_path.stem}_norm.wav")
    print(f"[TTS] Normalizing loudness to {target_lufs:.1f} LUFS (TP<={true_peak_db:.1f} dBTP)...", flush=True)
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-v",
            "error",
            "-i",
            str(wav_path),
            "-af",
            f"loudnorm=I={target_lufs}:TP={true_peak_db}:LRA=11",
            "-ac",
            "1",
            "-ar",
            str(DEFAULT_SAMPLE_RATE),
            "-c:a",
            "pcm_s16le",
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0 and tmp_path.exists():
        tmp_path.replace(wav_path)
    else:
        tmp_path.unlink(missing_ok=True)
        print(f"[TTS] Warning: loudnorm skipped ({(proc.stderr or '').strip()[:200]})", file=sys.stderr, flush=True)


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


def trim_trailing_silence(
    samples: np.ndarray,
    sample_rate: int,
    max_tail_sec: float = 0.25,
    threshold_ratio: float = 0.04,
) -> np.ndarray:
    """Trim excessive trailing dead air (> max_tail_sec) for seamless Shorts looping."""
    if samples.size == 0:
        return samples
    win = max(1, int(sample_rate * 0.02))
    n_wins = samples.size // win
    if n_wins < 2:
        return samples
    rms = np.sqrt(np.mean(samples[: n_wins * win].reshape(n_wins, win) ** 2, axis=1))
    peak = float(np.percentile(rms, 95)) if np.any(rms > 0) else 0.0
    if peak <= 1e-6:
        return samples
    thresh = max(0.004, peak * threshold_ratio)
    active = np.where(rms >= thresh)[0]
    if active.size == 0:
        return samples
    last_active_sample = min(samples.size, int((active[-1] + 1) * win))
    keep_end = min(samples.size, last_active_sample + int(round(max_tail_sec * sample_rate)))
    return samples[:keep_end]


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


class AlignmentSanityError(RuntimeError):
    """Raised when aligned step durations or anchors fail the real per-step sanity gate."""


_NUM_WORD_MAP = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "eleven": "11",
    "twelve": "12",
    "thirteen": "13",
    "fourteen": "14",
    "fifteen": "15",
    "sixteen": "16",
    "seventeen": "17",
    "eighteen": "18",
    "nineteen": "19",
    "twenty": "20",
    "thirty": "30",
    "forty": "40",
    "fifty": "50",
    "hundred": "100",
    "lock": "lakh",
    "lakh": "lakh",
}

_CONTENT_SCENES = frozenset({"hook", "brute_force", "complexity_race", "optimal", "summary"})


def resample_mono(samples: np.ndarray, src_sr: int, dst_sr: int = WHISPER_SAMPLE_RATE) -> np.ndarray:
    """Resample mono float32 audio cleanly via linear interpolation (zero PyAV dependency)."""
    arr = np.asarray(samples, dtype=np.float32)
    if arr.size == 0 or src_sr == dst_sr:
        return arr
    n_out = max(1, int(round(arr.size * float(dst_sr) / float(src_sr))))
    src_x = np.arange(arr.size, dtype=np.float64)
    dst_x = np.linspace(0.0, max(0.0, float(arr.size - 1)), n_out, dtype=np.float64)
    return np.interp(dst_x, src_x, arr).astype(np.float32)


def transcribe_words_whisper(
    samples: np.ndarray,
    sample_rate: int,
    model_name: str = DEFAULT_WHISPER_MODEL,
    language: str | None = DEFAULT_WHISPER_LANGUAGE,
) -> tuple[list[dict[str, Any]], str]:
    """Run faster-whisper on CPU (int8) with word_timestamps=True using a 16kHz numpy array."""
    from faster_whisper import WhisperModel

    lang_arg: str | None = None
    if language and language.strip().lower() not in ("auto", "none", ""):
        lang_arg = language.strip().lower()

    audio_16k = resample_mono(samples, sample_rate, WHISPER_SAMPLE_RATE)
    t0 = time.monotonic()
    print(
        f"[WHISPER] Loading model='{model_name}' (cpu, int8) | language={lang_arg or 'auto'}...",
        flush=True,
    )
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, info = model.transcribe(
        audio_16k,
        word_timestamps=True,
        beam_size=1,
        language=lang_arg,
        vad_filter=False,
    )
    words: list[dict[str, Any]] = []
    for seg in segments:
        for w in (seg.words or []):
            token_text = str(w.word or "").strip()
            if not token_text:
                continue
            words.append(
                {
                    "word": token_text,
                    "start": round(float(w.start), 4),
                    "end": round(float(w.end), 4),
                }
            )
    detected = str(getattr(info, "language", None) or lang_arg or "unknown")
    print(
        f"[WHISPER] Transcribed {len(words)} words (lang={detected}) in {time.monotonic() - t0:.1f}s",
        flush=True,
    )
    return words, detected


def tokenize_for_alignment(text: str) -> list[str]:
    """Normalize narration or Whisper text into lowercase alphanumeric alignment tokens."""
    spoken = normalize_narration_for_tts(text or "")
    cleaned = re.sub(r"[^a-z0-9\s]", " ", spoken.lower())
    out: list[str] = []
    for tok in cleaned.split():
        mapped = _NUM_WORD_MAP.get(tok, tok)
        if mapped:
            out.append(mapped)
    return out


def _token_similarity(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    ratio = difflib.SequenceMatcher(None, a, b).ratio()
    if len(a) >= 3 and len(b) >= 3 and a[:3] == b[:3]:
        return max(0.65, ratio)
    return ratio if ratio >= 0.70 else 0.0


def _phrase_match_score(
    phrase: list[str],
    tokens: list[dict[str, Any]],
    start_idx: int,
    window: int = 10,
) -> float:
    """Weighted monotonic fuzzy match of phrase against tokens[start_idx : start_idx + window]."""
    if not phrase or start_idx >= len(tokens):
        return 0.0
    end_idx = min(len(tokens), start_idx + window)
    weighted_sum = 0.0
    total_w = 0.0
    pos = start_idx
    for idx_p, pt in enumerate(phrase):
        imp = 1.6 if idx_p == 0 else (1.3 if idx_p < 3 else 1.0)
        total_w += imp
        best_s = 0.0
        best_j = pos
        for j in range(pos, min(end_idx, pos + 4)):
            sc = _token_similarity(pt, tokens[j]["tok"])
            if sc > best_s:
                best_s = sc
                best_j = j
        if best_s > 0.0:
            weighted_sum += best_s * imp
            pos = best_j + 1
    return weighted_sum / max(1e-6, total_w)


def _ends_sentence(raw_word: str) -> bool:
    return bool(re.search(r"[.!?]['\"\)\]]*$", (raw_word or "").strip()))


def compute_transition_cut_sec(
    prev_word_end: float,
    next_word_start: float,
    duration_sec: float,
    cushion_sec: float = TRANSITION_CUT_CUSHION_SEC,
) -> float:
    """Compute a safe scene-cut timestamp slightly after the previous word ends.

    Targets prev_word_end + cushion_sec (+0.18s..+0.25s range, default 0.22s) so the
    previous line lands cleanly, while strictly clamping <= next_word_start and
    <= duration_sec so it never overlaps the next step's first spoken word.
    """
    target = float(prev_word_end) + max(0.0, float(cushion_sec))
    safe_cap = min(float(duration_sec), float(next_word_start))
    return max(0.0, min(target, safe_cap))


def align_steps_with_whisper_words(
    steps: list[dict[str, Any]],
    transcribed_words: list[dict[str, Any]],
    duration_sec: float,
    fps: int = FPS,
    cut_cushion_sec: float = TRANSITION_CUT_CUSHION_SEC,
) -> tuple[list[dict[str, Any]], int, str]:
    """Sequentially align each step's normalized narration words to the Whisper word stream.

    Uses monotonic dynamic programming combining:
    - opening phrase match score at candidate start word j
    - closing phrase match score immediately before j
    - sentence-end punctuation boundary bonus (snapping cleanly to exact sentence starts)
    - natural inter-word gap bonus and mid-sentence cut penalty
    - soft positional prior preventing duplicate-word jumps
    """
    n_steps = len(steps)
    total_frames = max(n_steps, int(round(duration_sec * fps)))
    if n_steps == 0:
        return [], 0, "faster-whisper"

    tw: list[dict[str, Any]] = []
    for w in transcribed_words:
        raw = str(w.get("word") or "").strip()
        toks = tokenize_for_alignment(raw)
        if not toks:
            continue
        for t in toks:
            tw.append(
                {
                    "tok": t,
                    "start": float(w["start"]),
                    "end": float(w["end"]),
                    "raw": raw,
                }
            )

    if len(tw) < n_steps or n_steps == 1:
        mapped_steps, total_frames = map_steps_to_timeline(steps, duration_sec, [], fps)
        for s in mapped_steps:
            s["anchorSec"] = s["startSec"]
            s["anchorDeviationSec"] = 0.0
            s["firstWordsHeard"] = " ".join(x["raw"] for x in tw[:6])
            s["matchScore"] = 0.0
            s["splitConfidence"] = "LOW"
        return mapped_steps, total_frames, "faster-whisper(single-or-sparse-fallback)"

    step_toks = [
        tokenize_for_alignment(str(s.get("narration") or s.get("caption") or ""))
        for s in steps
    ]
    weights = [float(max(1, len(toks))) for toks in step_toks]
    total_sw = sum(weights)

    exp_word_pos: list[float] = []
    cum = 0.0
    for k in range(n_steps - 1):
        cum += weights[k]
        exp_word_pos.append((cum / total_sw) * len(tw))

    # Score candidate word indices for every internal boundary k = 1 .. n_steps - 1
    n_t = len(tw)
    scores_per_boundary: list[dict[int, tuple[float, float]]] = []
    for k in range(1, n_steps):
        open_p = step_toks[k][:8]
        close_p = list(reversed(step_toks[k - 1][-6:]))
        exp_j = exp_word_pos[k - 1]
        half_win = max(18, int(round(0.28 * n_t)))
        lo = max(1, int(exp_j - half_win))
        hi = min(n_t - 1, int(exp_j + half_win))
        layer_scores: dict[int, tuple[float, float]] = {}
        for j in range(lo, hi + 1):
            open_sc = _phrase_match_score(open_p, tw, j, window=10)
            rev_slice = [
                {"tok": tw[idx]["tok"]}
                for idx in range(j - 1, max(-1, j - 9), -1)
            ]
            close_sc = _phrase_match_score(close_p, rev_slice, 0, window=len(rev_slice)) if rev_slice else 0.0

            gap = max(0.0, tw[j]["start"] - tw[j - 1]["end"])
            prev_ends_sent = _ends_sentence(tw[j - 1]["raw"])
            sent_bonus = 0.42 if prev_ends_sent else (-0.18 if gap < 0.14 else 0.0)
            gap_bonus = min(0.30, gap * 0.65)
            pos_pen = (abs(j - exp_j) / max(1.0, float(n_t))) * 0.60

            # Also reward exact first-word match immediately after a sentence break
            exact_head = 0.25 if (open_p and _token_similarity(open_p[0], tw[j]["tok"]) >= 0.85) else 0.0
            total_sc = (1.15 * open_sc) + (0.60 * close_sc) + sent_bonus + gap_bonus + exact_head - pos_pen
            phrase_conf = max(open_sc, 0.55 * open_sc + 0.45 * close_sc)
            layer_scores[j] = (total_sc, phrase_conf)
        scores_per_boundary.append(layer_scores)

    # Monotonic DP choosing strictly increasing word indices j_1 < j_2 < ... < j_{N-1}
    dp: list[dict[int, tuple[float, int | None]]] = []
    min_words_between = 2 if n_t >= 3 * n_steps else 1
    for b_idx, layer_scores in enumerate(scores_per_boundary):
        layer: dict[int, tuple[float, int | None]] = {}
        for j, (sc, _) in layer_scores.items():
            if b_idx == 0:
                layer[j] = (sc, None)
            else:
                best_val = -1e18
                best_prev: int | None = None
                for pj, (pv, _) in dp[b_idx - 1].items():
                    if pj + min_words_between <= j and pv + sc > best_val:
                        best_val = pv + sc
                        best_prev = pj
                if best_prev is not None:
                    layer[j] = (best_val, best_prev)
        if not layer:
            # Fallback widening if narrow window conflicted
            prev_best_j = max(dp[-1], key=lambda x: dp[-1][x][0]) if dp else 0
            fallback_j = min(n_t - 1, prev_best_j + min_words_between)
            layer[fallback_j] = (0.0, prev_best_j)
        dp.append(layer)

    last_j = max(dp[-1], key=lambda j: dp[-1][j][0])
    chosen: list[int] = [0] * (n_steps - 1)
    cur: int | None = last_j
    for b_idx in range(n_steps - 2, -1, -1):
        assert cur is not None
        chosen[b_idx] = cur
        cur = dp[b_idx][cur][1]

    # Snap each internal cut slightly after previous step's last word ends (+0.22s cushion),
    # safely clamped so it never overlaps the next step's first spoken word or extends duration.
    next_word_starts = [0.0] + [max(0.0, min(duration_sec, tw[j]["start"])) for j in chosen] + [duration_sec]
    anchor_secs = [0.0] + [
        compute_transition_cut_sec(
            tw[j - 1]["end"],
            tw[j]["start"],
            duration_sec,
            cushion_sec=cut_cushion_sec,
        )
        for j in chosen
    ] + [duration_sec]
    start_word_idxs = [0] + chosen + [n_t]

    # Convert anchors cleanly to monotonic integer frame boundaries without crossing next_word_start
    frame_bounds: list[int] = [0]
    for i in range(1, n_steps):
        f = int(round(anchor_secs[i] * fps))
        max_non_overlap_f = int(math.floor(next_word_starts[i] * fps + 1e-9))
        f = min(f, max_non_overlap_f)
        remaining = n_steps - i
        f = max(frame_bounds[-1] + 1, min(total_frames - remaining, f))
        frame_bounds.append(f)
    frame_bounds.append(total_frames)

    mapped_steps: list[dict[str, Any]] = []
    for i, step in enumerate(steps):
        sf = frame_bounds[i]
        ef = frame_bounds[i + 1]
        st_sec = round(sf / float(fps), 4)
        en_sec = round(ef / float(fps), 4)
        anchor_s = round(anchor_secs[i], 4)
        dev_s = round(abs(st_sec - anchor_s), 4)

        w_start = start_word_idxs[i]
        w_end = min(n_t, max(w_start + 1, min(start_word_idxs[i + 1], w_start + 7)))
        heard = " ".join(x["raw"] for x in tw[w_start:w_end]).strip()

        if i == 0:
            p_conf = 1.0
        else:
            p_conf = scores_per_boundary[i - 1].get(chosen[i - 1], (0.0, 0.0))[1]
        conf_label = "HIGH" if p_conf >= 0.55 else ("MEDIUM" if p_conf >= 0.28 else "LOW")

        entry = dict(step)
        entry["weight"] = round(weights[i], 3)
        entry["startFrame"] = sf
        entry["endFrame"] = ef
        entry["durationInFrames"] = ef - sf
        entry["startSec"] = st_sec
        entry["endSec"] = en_sec
        entry["anchorSec"] = anchor_s
        entry["anchorDeviationSec"] = dev_s
        entry["firstWordsHeard"] = heard
        entry["matchScore"] = round(p_conf, 3)
        entry["splitConfidence"] = conf_label
        mapped_steps.append(entry)

    return mapped_steps, total_frames, "faster-whisper"


def validate_step_alignment(
    mapped_steps: list[dict[str, Any]],
    duration_sec: float,
    sync_mode: str,
    min_content_sec: float = MIN_CONTENT_STEP_SEC,
    max_outro_sec: float = MAX_OUTRO_SEC,
    max_outro_ratio: float = MAX_OUTRO_RATIO,
    max_anchor_deviation_sec: float = MAX_ANCHOR_DEVIATION_SEC,
) -> None:
    """Print the real per-step alignment table and raise AlignmentSanityError on bad splits."""
    print("[SYNC] step_id | startSec | endSec | durationSec | first_words_heard", flush=True)
    failures: list[str] = []
    for step in mapped_steps:
        sid = str(step.get("id") or "step")
        scene = str(step.get("scene") or "").lower()
        st = float(step["startSec"])
        en = float(step["endSec"])
        dur = en - st
        heard = str(step.get("firstWordsHeard") or "").strip()
        if not heard:
            heard = " ".join(str(step.get("narration") or step.get("caption") or "").split()[:6])
        print(
            f"[SYNC] {sid} | {st:.2f} | {en:.2f} | {dur:.2f} | {heard}",
            flush=True,
        )

        if scene in _CONTENT_SCENES and dur < min_content_sec:
            failures.append(
                f"{sid} ({scene}) duration {dur:.2f}s < minimum {min_content_sec:.2f}s"
            )
        if scene == "outro":
            ratio = dur / max(1e-6, duration_sec)
            if dur > max_outro_sec:
                failures.append(
                    f"{sid} (outro) duration {dur:.2f}s > maximum {max_outro_sec:.2f}s"
                )
            elif ratio > max_outro_ratio:
                failures.append(
                    f"{sid} (outro) share {ratio * 100:.1f}% > maximum {max_outro_ratio * 100:.0f}%"
                )
        if sync_mode == "whisper":
            anchor_dev = float(step.get("anchorDeviationSec") or 0.0)
            if anchor_dev > max_anchor_deviation_sec:
                failures.append(
                    f"{sid} boundary deviates {anchor_dev:.2f}s from spoken anchor > {max_anchor_deviation_sec:.2f}s"
                )

    if failures:
        detail = "; ".join(failures)
        print(f"[SYNC] SANITY GATE FAILED: {detail}", file=sys.stderr, flush=True)
        raise AlignmentSanityError(f"Step alignment sanity gate failed: {detail}")
    print(f"[SYNC] Sanity gate PASSED ({sync_mode}, {len(mapped_steps)} steps)", flush=True)


def stitch_per_step_wavs(
    step_wavs: list[tuple[np.ndarray, int]],
    silence_pad_sec: float = PER_STEP_SILENCE_PAD_SEC,
    target_sr: int | None = None,
) -> tuple[np.ndarray, int, list[tuple[int, int]]]:
    """Stitch one WAV per step with exact silence padding; return exact sample ranges."""
    if not step_wavs:
        raise ValueError("Cannot stitch empty step_wavs list")
    sr = int(target_sr or step_wavs[0][1])
    pad_samples = int(round(silence_pad_sec * sr))
    pad = np.zeros(pad_samples, dtype=np.float32) if pad_samples > 0 else np.zeros(0, dtype=np.float32)

    chunks: list[np.ndarray] = []
    ranges: list[tuple[int, int]] = []
    cursor = 0
    for idx, (raw_samples, wav_sr) in enumerate(step_wavs):
        s = resample_mono(raw_samples, wav_sr, sr)
        chunks.append(s)
        start_s = cursor
        cursor += s.size
        if idx < len(step_wavs) - 1 and pad_samples > 0:
            chunks.append(pad)
            cursor += pad_samples
        ranges.append((start_s, cursor))
    stitched = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
    return stitched, sr, ranges


def build_per_step_timeline(
    steps: list[dict[str, Any]],
    step_ranges_samples: list[tuple[int, int]],
    sample_rate: int,
    fps: int = FPS,
) -> tuple[list[dict[str, Any]], int, str]:
    """Lock every Remotion scene directly to its exact stitched WAV sample length (0.000s drift)."""
    total_samples = step_ranges_samples[-1][1] if step_ranges_samples else 0
    total_frames = max(len(steps), int(round((total_samples / float(sample_rate)) * fps)))

    mapped_steps: list[dict[str, Any]] = []
    prev_end_frame = 0
    for idx, (step, (s_start, s_end)) in enumerate(zip(steps, step_ranges_samples)):
        sf = prev_end_frame
        if idx == len(steps) - 1:
            ef = total_frames
        else:
            raw_ef = int(round((s_end / float(sample_rate)) * fps))
            remaining = len(steps) - 1 - idx
            ef = max(sf + 1, min(total_frames - remaining, raw_ef))
        prev_end_frame = ef

        spoken = normalize_narration_for_tts(str(step.get("narration") or step.get("caption") or ""))
        entry = dict(step)
        entry["weight"] = round(float(max(1, len(spoken.split()))), 3)
        entry["startFrame"] = sf
        entry["endFrame"] = ef
        entry["durationInFrames"] = ef - sf
        entry["startSec"] = round(sf / float(fps), 4)
        entry["endSec"] = round(ef / float(fps), 4)
        entry["anchorSec"] = round(s_start / float(sample_rate), 4)
        entry["anchorDeviationSec"] = 0.0
        entry["firstWordsHeard"] = " ".join(spoken.split()[:6])
        entry["splitConfidence"] = "EXACT"
        mapped_steps.append(entry)

    return mapped_steps, total_frames, "per-step-exact-wav"


def build_dry_run_samples(
    steps: list[dict[str, Any]],
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    gap_sec: float = 0.15,
) -> np.ndarray:
    """Build deterministic continuous tone-burst preview audio with tiny 0.15s gaps (no fake 0.85s silences)."""
    chunks: list[np.ndarray] = []
    for i, step in enumerate(steps):
        spoken = normalize_narration_for_tts(str(step.get("narration") or step.get("caption") or ""))
        words = max(4, len(spoken.split()))
        speech_dur = max(2.4, words / 2.6)
        n = int(round(speech_dur * sample_rate))
        t = np.linspace(0.0, speech_dur, n, endpoint=False)
        tone = (0.18 * np.sin(2.0 * np.pi * (220.0 + i * 16.0) * t)).astype(np.float32)
        fade = min(int(0.04 * sample_rate), n // 4)
        if fade > 1:
            tone[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
            tone[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
        chunks.append(tone)
        if i < len(steps) - 1 and gap_sec > 0:
            chunks.append(np.zeros(int(round(gap_sec * sample_rate)), dtype=np.float32))
    return np.concatenate(chunks) if chunks else np.zeros(sample_rate, dtype=np.float32)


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
        elif "concept" in sid:
            scene = "concept"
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
        if s.get("array") is not None:
            norm_step["array"] = list(s["array"])
        elif s.get("arrayValues") is not None:
            norm_step["array"] = list(s["arrayValues"])
        for opt_key in (
            "stackItems",
            "stackValues",
            "stackAction",
            "stackActionItem",
            "stackLabel",
            "conceptText",
            "conceptSubtitle",
            "visualType",
            "arrowDirections",
            "reversedCount",
            "nullLabel",
            "treeNodes",
            "grid",
            "gridVisited",
            "islandsCount",
            "heapItems",
            "dpValues",
            "dpArrows",
            "intervals",
            "waterLevels",
            "buckets",
        ):
            if s.get(opt_key) is not None:
                norm_step[opt_key] = s[opt_key]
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
    alignment_method: str | None = None,
    sync_mode: str | None = None,
    max_anchor_deviation_sec: float | None = None,
) -> dict[str, Any]:
    audio_meta: dict[str, Any] = {
        "voFile": vo_file,
        "sfxFile": sfx_file,
        "sampleRate": sample_rate,
        "sfxStartAfterSec": sfx_start_after_sec,
        "mode": mode,
    }
    if alignment_method is not None:
        audio_meta["alignmentMethod"] = alignment_method
    if sync_mode is not None:
        audio_meta["syncMode"] = sync_mode
    if max_anchor_deviation_sec is not None:
        audio_meta["maxAnchorDeviationSec"] = round(max_anchor_deviation_sec, 4)

    ep_meta: dict[str, Any] = {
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
    }
    if episode.get("arrayLabel") is not None:
        ep_meta["arrayLabel"] = episode.get("arrayLabel")
    if episode.get("targetLabel") is not None:
        ep_meta["targetLabel"] = episode.get("targetLabel")
    if episode.get("visualType") is not None:
        ep_meta["visualType"] = episode.get("visualType")
    if episode.get("nullLabel") is not None:
        ep_meta["nullLabel"] = episode.get("nullLabel")
    for extra_key in ("list1", "list2", "gas", "cost", "diff", "pairedArrays"):
        if episode.get(extra_key) is not None:
            ep_meta[extra_key] = episode.get(extra_key)
    yt_desc = (episode.get("youtube") or {}).get("description") if isinstance(episode.get("youtube"), dict) else None
    if yt_desc:
        ep_meta["description"] = str(yt_desc)

    return {
        "version": "1.0.0",
        "fps": FPS,
        "width": VIDEO_WIDTH,
        "height": VIDEO_HEIGHT,
        "durationSec": round(duration_sec, 4),
        "durationInFrames": total_frames,
        "episode": ep_meta,
        "audio": audio_meta,
        "pausesSec": pauses_sec,
        "sfxEvents": sfx_events,
        "steps": mapped_steps,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate Gemini TTS voiceover, exact-synced timeline.json, and post-3.5s SFX."
    )
    parser.add_argument("--episode", required=True, help="Path to episode JSON in queue/")
    parser.add_argument("--output-dir", default="public", help="Output directory (default: public)")
    parser.add_argument(
        "--sync-mode",
        choices=("whisper", "per-step"),
        default=None,
        help="Alignment mode: 'whisper' (default, 1 TTS call + faster-whisper word alignment) "
        "or 'per-step' (1 TTS call per step, exact WAV sample lock).",
    )
    parser.add_argument(
        "--whisper-model",
        default=None,
        help="faster-whisper CPU model size (default: WHISPER_MODEL env or 'base').",
    )
    parser.add_argument(
        "--whisper-language",
        default=None,
        help="Whisper language code (default: WHISPER_LANGUAGE env or 'en'; use 'auto' to auto-detect).",
    )
    parser.add_argument(
        "--per-step-delay",
        type=float,
        default=None,
        help="Delay in seconds between per-step Gemini TTS API calls (default: 21.0s for 3 RPM free tier).",
    )
    parser.add_argument(
        "--existing-wav",
        default=None,
        help="Optional pre-generated vo.wav to align with faster-whisper without calling Gemini TTS.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Skip Gemini API call and generate continuous preview vo.wav (0.15s gaps) + sfx.wav + timeline.json",
    )
    parser.add_argument(
        "--timeline-only",
        action="store_true",
        help="Emit only timeline.json with voFile/sfxFile set to null (useful for committed fallback)",
    )
    parser.add_argument(
        "--voice",
        default=None,
        help="Gemini TTS voice name (defaults to TTS_VOICE env var or Rasalgethi)",
    )
    parser.add_argument(
        "--atempo",
        type=float,
        default=None,
        help="Optional ffmpeg atempo speedup (defaults to TTS_ATEMPO env var or 1.0)",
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

    env_sync_mode = os.environ.get("SYNC_MODE", "").strip().lower()
    sync_mode = (args.sync_mode or env_sync_mode or DEFAULT_SYNC_MODE).strip().lower()
    if sync_mode not in ("whisper", "per-step"):
        print(f"ERROR: Invalid sync mode '{sync_mode}'. Choose 'whisper' or 'per-step'.", file=sys.stderr)
        return 1

    whisper_model = (
        args.whisper_model or os.environ.get("WHISPER_MODEL", "").strip() or DEFAULT_WHISPER_MODEL
    )
    whisper_language = (
        args.whisper_language or os.environ.get("WHISPER_LANGUAGE", "").strip() or DEFAULT_WHISPER_LANGUAGE
    )
    env_delay = os.environ.get("TTS_PER_STEP_DELAY_SEC", "").strip()
    per_step_delay = float(
        args.per_step_delay
        if args.per_step_delay is not None
        else (env_delay if env_delay else PER_STEP_DEFAULT_DELAY_SEC)
    )

    env_voice = os.environ.get("TTS_VOICE", "").strip()
    voice_name = (args.voice or env_voice or DEFAULT_VOICE_NAME).strip()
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

    narration_script = PAUSE_MARKER.join(
        normalize_narration_for_tts((s.get("narration") or s.get("caption") or "").strip())
        for s in steps
        if (s.get("narration") or s.get("caption") or "").strip()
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
            alignment_method="timeline-only",
            sync_mode="timeline-only",
        )
        timeline_path.write_text(json.dumps(timeline, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"[SYNC] Wrote fallback timeline: {timeline_path} ({total_frames} frames / {duration_sec:.2f}s)", flush=True)
        return 0

    print(f"[TTS] Using voice={voice_name} | atempo={tts_atempo} | sync_mode={sync_mode}", flush=True)

    pauses_sec = []
    max_anchor_dev = 0.0

    if args.dry_run:
        print(
            f"[SYNC] Dry-run mode: generating continuous preview vo.wav (0.15s gaps) and sfx.wav "
            f"(after {sfx_start_after_sec}s); using proportional preview timing.",
            flush=True,
        )
        sample_rate = DEFAULT_SAMPLE_RATE
        vo_samples = build_dry_run_samples(steps, sample_rate, gap_sec=0.15)
        write_wav_samples(vo_path, vo_samples, sample_rate)
        duration_sec = len(vo_samples) / float(sample_rate)
        mode = "dry-run"
        mapped_steps, total_frames = map_steps_to_timeline(steps, duration_sec, [], FPS)
        alignment_method = "dry-run-proportional-preview"
    elif args.existing_wav:
        existing_path = Path(args.existing_wav)
        if not existing_path.exists():
            print(f"ERROR: --existing-wav file not found: {existing_path}", file=sys.stderr)
            return 1
        if existing_path.resolve() != vo_path.resolve():
            shutil.copy2(existing_path, vo_path)
        vo_samples, sample_rate = load_wav_samples(vo_path)
        duration_sec = len(vo_samples) / float(sample_rate)
        mode = "gemini-tts"
        pauses_sec = detect_speech_pauses(vo_samples, sample_rate)
        words, detected_lang = transcribe_words_whisper(
            vo_samples,
            sample_rate,
            model_name=whisper_model,
            language=whisper_language,
        )
        mapped_steps, total_frames, alignment_method = align_steps_with_whisper_words(
            steps=steps,
            transcribed_words=words,
            duration_sec=duration_sec,
            fps=FPS,
        )
        alignment_method = f"{alignment_method}({whisper_model},lang={detected_lang})"
        max_anchor_dev = max((float(s.get("anchorDeviationSec") or 0.0) for s in mapped_steps), default=0.0)
    elif sync_mode == "per-step":
        if not api_key:
            print("ERROR: GEMINI_API_KEY env var is required for --sync-mode per-step.", file=sys.stderr, flush=True)
            return 1
        step_wavs: list[tuple[np.ndarray, int]] = []
        tmp_dir = output_dir / "_step_wavs"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            for idx, step in enumerate(steps):
                spoken = normalize_narration_for_tts(str(step.get("narration") or step.get("caption") or "").strip())
                if not spoken:
                    raise ValueError(f"Step {step.get('id')} has empty narration for per-step TTS.")
                print(
                    f"[TTS] Generating step {idx + 1}/{len(steps)} ({step.get('id')}) using {GEMINI_TTS_MODEL}...",
                    flush=True,
                )
                wav_bytes, sr = generate_tts_wav(
                    script_text=spoken,
                    api_key=api_key,
                    voice_name=voice_name,
                )
                step_wav_path = tmp_dir / f"{idx + 1:02d}_{step.get('id', 'step')}.wav"
                step_wav_path.write_bytes(wav_bytes)
                apply_atempo(step_wav_path, tts_atempo)
                s_samples, s_sr = load_wav_samples(step_wav_path)
                step_wavs.append((s_samples, s_sr))
                if idx < len(steps) - 1 and per_step_delay > 0:
                    print(f"[TTS] Waiting {per_step_delay:.1f}s before next step call (rate-limit guard)...", flush=True)
                    time.sleep(per_step_delay)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        vo_samples, sample_rate, step_ranges = stitch_per_step_wavs(
            step_wavs,
            silence_pad_sec=PER_STEP_SILENCE_PAD_SEC,
        )
        vo_samples = trim_trailing_silence(vo_samples, sample_rate, max_tail_sec=0.25)
        if step_ranges:
            last_start, last_end = step_ranges[-1]
            step_ranges[-1] = (last_start, min(last_end, len(vo_samples)))
        write_wav_samples(vo_path, vo_samples, sample_rate)
        normalize_loudness_wav(vo_path)
        vo_samples, sample_rate = load_wav_samples(vo_path)
        duration_sec = len(vo_samples) / float(sample_rate)
        mode = "gemini-tts"
        pauses_sec = detect_speech_pauses(vo_samples, sample_rate)
        mapped_steps, total_frames, alignment_method = build_per_step_timeline(
            steps=steps,
            step_ranges_samples=step_ranges,
            sample_rate=sample_rate,
            fps=FPS,
        )
        max_anchor_dev = 0.0
    else:
        if not api_key:
            print("ERROR: GEMINI_API_KEY env var is required (or pass --dry-run).", file=sys.stderr, flush=True)
            return 1
        print(
            f"[TTS] Generating Hinglish voiceover using {GEMINI_TTS_MODEL} (1 call, normalized math/code)...",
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
        trimmed = trim_trailing_silence(vo_samples, sample_rate, max_tail_sec=0.25)
        if len(trimmed) < len(vo_samples):
            vo_samples = trimmed
            write_wav_samples(vo_path, vo_samples, sample_rate)
        normalize_loudness_wav(vo_path)
        vo_samples, sample_rate = load_wav_samples(vo_path)
        duration_sec = len(vo_samples) / float(sample_rate)
        mode = "gemini-tts"
        pauses_sec = detect_speech_pauses(vo_samples, sample_rate)
        words, detected_lang = transcribe_words_whisper(
            vo_samples,
            sample_rate,
            model_name=whisper_model,
            language=whisper_language,
        )
        mapped_steps, total_frames, alignment_method = align_steps_with_whisper_words(
            steps=steps,
            transcribed_words=words,
            duration_sec=duration_sec,
            fps=FPS,
        )
        alignment_method = f"{alignment_method}({whisper_model},lang={detected_lang})"
        max_anchor_dev = max((float(s.get("anchorDeviationSec") or 0.0) for s in mapped_steps), default=0.0)

    # Real per-step sanity gate (always prints table; blocks publish on bad splits in live modes)
    try:
        validate_step_alignment(
            mapped_steps=mapped_steps,
            duration_sec=duration_sec,
            sync_mode="dry-run" if args.dry_run else sync_mode,
        )
    except AlignmentSanityError as exc:
        print(f"ERROR: {exc}", file=sys.stderr, flush=True)
        return 1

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
        alignment_method=alignment_method,
        sync_mode="dry-run" if args.dry_run else sync_mode,
        max_anchor_deviation_sec=max_anchor_dev,
    )
    timeline_path.write_text(
        json.dumps(timeline, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print(
        f"[SYNC] Done ({mode}): {duration_sec:.2f}s | {total_frames} frames @ {FPS}fps | "
        f"method={alignment_method} | max_anchor_dev={max_anchor_dev:.4f}s | "
        f"{len(pauses_sec)} pauses | {len(sfx_events)} SFX events (all >= {sfx_start_after_sec}s)",
        flush=True,
    )
    print(f"[SYNC] Outputs: {vo_path}, {sfx_path}, {timeline_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
