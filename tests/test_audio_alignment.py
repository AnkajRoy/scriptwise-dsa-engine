#!/usr/bin/env python3
"""Unit tests for word-level forced alignment, per-step WAV stitching,
and the real per-step sanity gate in scripts/generate_audio_and_sync.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import generate_audio_and_sync as gas  # noqa: E402


def _build_continuous_word_stream(
    step_texts: list[str],
    words_per_sec: float = 2.6,
    inter_step_gap_sec: float = 0.15,
) -> tuple[list[dict], list[float], float]:
    """Create a realistic continuous word-timestamp stream with tiny 0.15s gaps (NO 0.85s artificial gaps)."""
    word_dur = 1.0 / words_per_sec
    stream: list[dict] = []
    expected_starts: list[float] = []
    t = 0.0
    for idx, text in enumerate(step_texts):
        expected_starts.append(round(t, 4))
        tokens = text.split()
        for tok in tokens:
            stream.append({"word": tok, "start": round(t, 4), "end": round(t + word_dur * 0.92, 4)})
            t += word_dur
        if idx < len(step_texts) - 1:
            t += inter_step_gap_sec
    return stream, expected_starts, round(t, 4)


def test_aligner_hits_exact_sentence_starts_with_tiny_015s_gaps():
    steps = [
        {
            "id": "s1_hook",
            "scene": "hook",
            "narration": "Day 22 of 30! Do sorted Linked Lists hain: 1, 3, 5 aur 2, 4, 6. Inko merge karna hai.",
        },
        {
            "id": "s2_brute",
            "scene": "brute_force",
            "narration": "Beginners first node decide karne mein bug kar dete hain. Senior engineers Dummy Node banate hain.",
        },
        {
            "id": "s3_race",
            "scene": "complexity_race",
            "narration": "Dummy node ek placeholder head hai. Loop mein bas smaller value attach karte jao return dummy.next.",
        },
        {
            "id": "s4_trace1",
            "scene": "optimal",
            "narration": "One aur two compare hue, one chhota hai attach karo. Phir three aur two compare hue, two attach karo.",
        },
        {
            "id": "s5_trace2",
            "scene": "optimal",
            "narration": "Jab ek list khatam ho jaye bachi hui list seedha tail.next par chipka do. Clean O(n+m) time.",
        },
        {
            "id": "s6_summary",
            "scene": "summary",
            "narration": "Dummy node har Linked List modification question ko 10x cleaner aur bug-free bana deta hai.",
        },
        {
            "id": "s7_outro",
            "scene": "outro",
            "narration": "Kal se shuru Trees and Graphs! Day 23 mein dekhenge Max Depth of Binary Tree.",
        },
    ]

    # Realistic continuous stream with ONLY 0.15s gaps (NO 0.85s pauses!)
    stream, expected_starts, dur = _build_continuous_word_stream(
        [s["narration"] for s in steps],
        words_per_sec=2.9,
        inter_step_gap_sec=0.15,
    )

    mapped, total_frames, method = gas.align_steps_with_whisper_words(
        steps=steps,
        transcribed_words=stream,
        duration_sec=dur,
        fps=gas.FPS,
    )
    assert method == "faster-whisper"
    assert total_frames == int(round(dur * gas.FPS))
    assert len(mapped) == len(steps)

    # Every single step must land on its exact sentence start (within 1 video frame = 0.034s)
    for i, (m, exp_s) in enumerate(zip(mapped, expected_starts)):
        assert abs(m["startSec"] - exp_s) <= 0.05, (
            f"Step {m['id']} started at {m['startSec']:.2f}s, expected {exp_s:.2f}s"
        )
        assert m["anchorDeviationSec"] <= 0.05

    gas.validate_step_alignment(mapped, dur, sync_mode="whisper")


def test_aligner_handles_hinglish_noise_and_number_words_continuous_wav():
    steps = [
        {"id": "s1_hook", "scene": "hook", "narration": "Day 21 of 30! Linked list mein cycle hai ya nahi check karein bina extra space ke."},
        {"id": "s2_brute", "scene": "brute_force", "narration": "Hash set se cycle detect ho jata hai. Lekin agar 10 lakh nodes ho toh extra memory lagti hai."},
        {"id": "s3_race", "scene": "complexity_race", "narration": "Track par two runners imagine karo. Slow one step leta hai fast two steps."},
        {"id": "s4_trace1", "scene": "optimal", "narration": "Cycle ke andar enter hone ke baad distance har step mein exactly one kam hota hai."},
        {"id": "s5_trace2", "scene": "optimal", "narration": "Jahan slow aur fast same node par mil jayein cycle confirmed. Fast None toh list straight."},
        {"id": "s6_summary", "scene": "summary", "narration": "Same tortoise and hare trick se linked list ka middle node aur cycle start milta hai."},
        {"id": "s7_outro", "scene": "outro", "narration": "Day 22 mein seekhenge dummy node trick Merge Two Sorted Lists."},
    ]

    # Slightly noisy/transliterated Whisper-like tokens with tiny 0.15s gaps
    noisy_texts = [
        "Day 21 of 30. Linked list main cycle hai ya nahin check karein bina extra space ke.",
        "Hash set say cycle detect ho jata hai. Lekin agar 10 lock nodes ho toh extra memory lagti hai.",
        "Track per 2 runners imagine karo. Slow 1 step leta hai fast 2 steps.",
        "Cycle ke andar enter hone ke bad distance har step main exactly 1 kam hota hai.",
        "Jaha slow aur fast same node per mil jayen cycle confirmed. Fast none toh list straight.",
        "Same tautas and hare trick se linked list ka middle node aur cycle start milta hai.",
        "Day 22 main seekhenge dummy node trick Merge Two Sorted Lists.",
    ]
    stream, expected_starts, dur = _build_continuous_word_stream(
        noisy_texts,
        words_per_sec=3.0,
        inter_step_gap_sec=0.15,
    )
    mapped, _, _ = gas.align_steps_with_whisper_words(steps, stream, dur, fps=gas.FPS)
    for m, exp_s in zip(mapped, expected_starts):
        assert abs(m["startSec"] - exp_s) <= 0.10, (
            f"Step {m['id']} drifted: got {m['startSec']:.2f}s vs expected {exp_s:.2f}s"
        )
    gas.validate_step_alignment(mapped, dur, sync_mode="whisper")


def test_sanity_gate_catches_real_day21_short_race_and_bloated_outro():
    # Mirrors the real broken silencedetect output from run 53168727386
    broken_steps = [
        {"id": "s1_hook", "scene": "hook", "startSec": 0.00, "endSec": 7.60, "anchorDeviationSec": 0.0, "firstWordsHeard": "Day 21"},
        {"id": "s2_brute", "scene": "brute_force", "startSec": 7.60, "endSec": 12.67, "anchorDeviationSec": 0.0, "firstWordsHeard": "Hash set"},
        {"id": "s3_race", "scene": "complexity_race", "startSec": 12.67, "endSec": 14.63, "anchorDeviationSec": 0.0, "firstWordsHeard": "Track"},
        {"id": "s4_trace1", "scene": "optimal", "startSec": 14.63, "endSec": 16.93, "anchorDeviationSec": 0.0, "firstWordsHeard": "Cycle"},
        {"id": "s5_trace2", "scene": "optimal", "startSec": 16.93, "endSec": 19.90, "anchorDeviationSec": 0.0, "firstWordsHeard": "Slow"},
        {"id": "s6_summary", "scene": "summary", "startSec": 19.90, "endSec": 27.23, "anchorDeviationSec": 0.0, "firstWordsHeard": "Bonus"},
        {"id": "s7_outro", "scene": "outro", "startSec": 27.23, "endSec": 41.93, "anchorDeviationSec": 0.0, "firstWordsHeard": "Day 22"},
    ]
    with pytest.raises(gas.AlignmentSanityError) as exc_info:
        gas.validate_step_alignment(broken_steps, duration_sec=41.93, sync_mode="whisper")
    msg = str(exc_info.value)
    assert "s3_race" in msg
    assert "s7_outro" in msg


def test_sanity_gate_catches_anchor_deviation_over_3_5s():
    bad_anchor = [
        {"id": "s1_hook", "scene": "hook", "startSec": 0.0, "endSec": 6.0, "anchorDeviationSec": 0.0, "firstWordsHeard": "Day 1"},
        {"id": "s2_outro", "scene": "outro", "startSec": 6.0, "endSec": 10.0, "anchorDeviationSec": 4.2, "firstWordsHeard": "Bye"},
    ]
    with pytest.raises(gas.AlignmentSanityError) as exc_info:
        gas.validate_step_alignment(bad_anchor, duration_sec=10.0, sync_mode="whisper")
    assert "4.20s" in str(exc_info.value)


def test_per_step_wav_stitching_exact_sample_lock_zero_drift():
    sr = 24000
    durs = [3.2, 2.8, 4.1, 3.0]
    step_wavs = [(np.full(int(round(d * sr)), 0.1, dtype=np.float32), sr) for d in durs]
    stitched, out_sr, ranges = gas.stitch_per_step_wavs(step_wavs, silence_pad_sec=0.25)
    assert out_sr == sr
    expected_total = sum(len(w[0]) for w in step_wavs) + int(round(0.25 * sr)) * (len(step_wavs) - 1)
    assert len(stitched) == expected_total

    steps = [
        {"id": "s1_hook", "scene": "hook", "narration": "Hook narration"},
        {"id": "s2_brute", "scene": "brute_force", "narration": "Brute force narration"},
        {"id": "s3_optimal", "scene": "optimal", "narration": "Optimal narration"},
        {"id": "s4_outro", "scene": "outro", "narration": "Outro narration"},
    ]
    mapped, total_frames, method = gas.build_per_step_timeline(steps, ranges, out_sr, fps=30)
    assert method == "per-step-exact-wav"
    assert total_frames == int(round((expected_total / sr) * 30))
    for m, (rs, _) in zip(mapped, ranges):
        assert abs(m["startSec"] - (rs / sr)) <= (1.0 / 30.0)
        assert m["anchorDeviationSec"] == 0.0
    gas.validate_step_alignment(mapped, expected_total / sr, sync_mode="per-step")


def test_dry_run_uses_tiny_015s_gaps_not_085s():
    sr = 24000
    steps = [
        {"id": "s1", "scene": "hook", "narration": "One two three four five six"},
        {"id": "s2", "scene": "optimal", "narration": "Seven eight nine ten eleven twelve"},
    ]
    samples = gas.build_dry_run_samples(steps, sample_rate=sr, gap_sec=0.15)
    # Count longest internal zero run; must be ~0.15s, never 0.85s
    is_zero = np.abs(samples) < 1e-6
    longest = 0
    cur = 0
    for z in is_zero:
        if z:
            cur += 1
            longest = max(longest, cur)
        else:
            cur = 0
    assert 0.10 <= (longest / sr) <= 0.20, f"Unexpected dry-run gap duration: {longest / sr:.3f}s"


def test_sfx_guard_strictly_zero_before_3_5_seconds():
    sr = 24000
    steps = [
        {"id": "s1", "scene": "hook", "startSec": 0.0, "startFrame": 0, "sfx": "pop"},
        {"id": "s2", "scene": "optimal", "startSec": 2.1, "startFrame": 63, "sfx": "whoosh"},
        {"id": "s3", "scene": "summary", "startSec": 5.0, "startFrame": 150, "sfx": "match"},
    ]
    track, events = gas.synthesize_sfx_track(steps, total_samples=sr * 8, sample_rate=sr)
    assert np.all(track[: int(3.5 * sr)] == 0.0)
    assert len(events) == 1 and events[0]["stepId"] == "s3"


def test_normalize_narration_for_tts():
    text = "O(n^2) vs O(n log n) -> O(1) if a <= b and c != d"
    out = gas.normalize_narration_for_tts(text)
    assert "O of n squared" in out
    assert "O of n log n" in out
    assert "O of 1" in out
    assert "->" not in out and "<=" not in out and "!=" not in out


def test_transition_cut_cushion_never_crosses_next_word():
    # Comfortable 0.50s gap -> lands at prev_end + 0.22s (within +0.18s..+0.25s)
    cut_wide = gas.compute_transition_cut_sec(prev_word_end=7.00, next_word_start=7.50, duration_sec=40.0)
    assert 7.18 <= cut_wide <= 7.25
    assert cut_wide <= 7.50

    # Tight 0.10s gap -> clamped strictly to next_word_start
    cut_tight = gas.compute_transition_cut_sec(prev_word_end=7.00, next_word_start=7.10, duration_sec=40.0)
    assert cut_tight == pytest.approx(7.10)

    # Slight Whisper overlap -> still clamped <= next_word_start
    cut_overlap = gas.compute_transition_cut_sec(prev_word_end=7.20, next_word_start=7.15, duration_sec=40.0)
    assert cut_overlap == pytest.approx(7.15)

    # Clamped safely to total audio duration
    cut_end = gas.compute_transition_cut_sec(prev_word_end=39.90, next_word_start=40.50, duration_sec=40.0)
    assert cut_end == pytest.approx(40.0)

    # End-to-end aligner check with 0.55s breath pause between steps
    steps = [
        {"id": "s1_hook", "scene": "hook", "narration": "Aaj dekhte hain Gas Station problem ka simple greedy trick."},
        {"id": "s2_brute", "scene": "brute_force", "narration": "Brute force har station se start karke poora circle check karta hai."},
        {"id": "s3_opt", "scene": "optimal", "narration": "Tank negative hote hi agle station se fresh start karo."},
        {"id": "s4_outro", "scene": "outro", "narration": "Revision ke liye save karo aur next episode dekho."},
    ]
    stream, expected_starts, dur = _build_continuous_word_stream(
        [s["narration"] for s in steps],
        words_per_sec=2.8,
        inter_step_gap_sec=0.55,
    )
    mapped, total_frames, _ = gas.align_steps_with_whisper_words(steps, stream, dur, fps=gas.FPS)
    assert mapped[-1]["endFrame"] == total_frames
    assert mapped[-1]["endSec"] == pytest.approx(total_frames / gas.FPS, abs=0.001)

    # Verify every internal boundary lands after prev word end AND strictly <= next word start
    for i in range(1, len(mapped)):
        next_first_start = expected_starts[i]
        # Find the preceding word end right before next_first_start
        prev_words = [w for w in stream if w["start"] < next_first_start]
        prev_last_end = prev_words[-1]["end"]
        cut_s = mapped[i]["startSec"]
        assert cut_s == mapped[i - 1]["endSec"]
        assert cut_s >= prev_last_end + 0.18, f"Boundary {i} cut too early: {cut_s} vs prev_end={prev_last_end}"
        assert cut_s <= next_first_start + 1e-6, f"Boundary {i} crossed next word: {cut_s} > {next_first_start}"


def test_question_step_passes_validate_episode():
    import validate_episode as ve

    assert "question" in ve.KNOWN_SCENES
    assert "concept" in ve.KNOWN_SCENES

    for q_scene in ("concept", "question"):
        ep = {
            "id": "day39_question_flow",
            "dayLabel": "DAY 39/30",
            "series": "ScriptWise",
            "handle": "@stackbyankaj",
            "title": "Gas Station Problem",
            "subtitle": "Greedy • LeetCode #134",
            "target": "start = 3",
            "array": [-2, -2, -2, 3, 3],
            "code": {
                "filename": "gas_station.py",
                "language": "python",
                "lines": ["def solve(gas, cost):", "    return 3"],
            },
            "outroRecipients": [{"name": "Krishna", "initials": "K", "accentColor": "#38BDF8"}],
            "youtube": {
                "title": "Gas Station Explained",
                "description": "Clean beginner walkthrough without raw arrows.",
                "tags": ["dsa", "python"],
                "categoryId": "27",
            },
            "instagram": {"caption": "Save for interviews!"},
            "steps": [
                {
                    "id": "s1_hook",
                    "scene": "hook",
                    "phaseLabel": "HOOK",
                    "title": "Can You Complete the Loop?",
                    "caption": "Har station try karein?",
                    "narration": "Can you complete the circular gas station loop?",
                    "weight": 1,
                    "sfx": "none",
                    "activeLines": [1],
                },
                {
                    "id": "s2_question",
                    "scene": q_scene,
                    "phaseLabel": "QUESTION",
                    "title": "What Is Given?",
                    "caption": "Find starting index to finish full circle.",
                    "narration": "Given gas and cost arrays, return the unique starting index.",
                    "weight": 1,
                    "sfx": "pop",
                    "activeLines": [1],
                },
                {
                    "id": "s3_summary",
                    "scene": "summary",
                    "phaseLabel": "SUMMARY",
                    "title": "Key Takeaway",
                    "caption": "Reset start when tank drops below zero.",
                    "narration": "Reset start when tank drops below zero.",
                    "weight": 1,
                    "sfx": "match",
                    "activeLines": [2],
                },
            ],
        }
        assert ve.validate_episode(ep) == []

