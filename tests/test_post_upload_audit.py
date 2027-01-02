#!/usr/bin/env python3
"""Unit tests for the post-upload QA audit agent and pre-render feedback gate."""

from __future__ import annotations

import datetime as dt
import json
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import apply_feedback_gate as gate  # noqa: E402
import generate_audio_and_sync as gas  # noqa: E402
import post_upload_audit as audit  # noqa: E402


def _write_wav(path: Path, samples: np.ndarray, sr: int = 24000) -> None:
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def test_sync_drift_detection_warn_and_critical():
    tl_steps = [
        {"id": "s1_hook", "scene": "hook", "startSec": 0.0, "endSec": 5.0},
        {"id": "s2_opt", "scene": "optimal", "startSec": 5.0, "endSec": 10.0},
        {"id": "s3_outro", "scene": "outro", "startSec": 10.0, "endSec": 17.2},
    ]
    realigned = [
        {"id": "s1_hook", "scene": "hook", "startSec": 0.0, "endSec": 5.18},
        {"id": "s2_opt", "scene": "optimal", "startSec": 5.32, "endSec": 10.0},  # 0.32s > 0.25s critical
        {"id": "s3_outro", "scene": "outro", "startSec": 10.18, "endSec": 17.2},  # 0.18s > 0.15s warning
    ]
    max_delta, issues = audit.evaluate_sync_deltas(tl_steps, realigned)
    assert max_delta == pytest.approx(0.32, abs=0.01)
    rules = {i["auto_rule"] for i in issues}
    assert "sync_drift_gt_0_25s" in rules
    assert "sync_drift_gt_0_15s" in rules
    assert "outro_too_long" in rules


def test_sfx_before_3_5s_failure(tmp_path: Path):
    sr = 24000
    bad_sfx = np.zeros(sr * 6, dtype=np.float32)
    bad_sfx[int(1.2 * sr)] = 0.25
    bad_path = tmp_path / "bad_sfx.wav"
    _write_wav(bad_path, bad_sfx, sr)
    res_bad = audit.check_sfx_first_3_5s(bad_path)
    assert res_bad["checked"] is True
    assert res_bad["passed"] is False
    assert res_bad["peak_head"] > 0.2

    good_sfx = np.zeros(sr * 6, dtype=np.float32)
    good_sfx[int(4.1 * sr)] = 0.25
    good_path = tmp_path / "good_sfx.wav"
    _write_wav(good_path, good_sfx, sr)
    res_good = audit.check_sfx_first_3_5s(good_path)
    assert res_good["passed"] is True
    assert res_good["peak_head"] == 0.0


def test_lufs_and_clipping_parsing():
    ebur_stderr = """
[Parsed_ebur128_0 @ 0x55] t: 10.0 TARGET:-23 LUFS M: -15.2 S: -14.1 I: -14.3 LUFS LRA: 4.1 LUFTPK: -0.4 dBFS
[Parsed_ebur128_0 @ 0x55] Summary:

  Integrated loudness:
    I:         -18.7 LUFS
    Threshold: -29.0 LUFS

  Loudness range:
    LRA:         4.2 LU

  True peak:
    Peak:       -0.4 dBFS
"""
    metrics = audit.parse_ebur128_metrics(ebur_stderr)
    assert metrics["integrated_lufs"] == pytest.approx(-18.7)
    assert metrics["true_peak_dbtp"] == pytest.approx(-0.4)

    vol_stderr = """
[Parsed_volumedetect_0 @ 0x55] mean_volume: -16.4 dB
[Parsed_volumedetect_0 @ 0x55] max_volume: -0.2 dB
"""
    vol = audit.parse_volumedetect_metrics(vol_stderr)
    assert vol["mean_volume_db"] == pytest.approx(-16.4)
    assert vol["max_volume_db"] == pytest.approx(-0.2)

    sil_stderr = """
[silencedetect @ 0x55] silence_start: 12.1
[silencedetect @ 0x55] silence_end: 14.5 | silence_duration: 2.4
[silencedetect @ 0x55] silence_start: 0.0
[silencedetect @ 0x55] silence_end: 2.1 | silence_duration: 2.1
"""
    gaps = audit.parse_mid_speech_silences(sil_stderr, total_duration=40.0)
    assert len(gaps) == 1
    assert gaps[0]["duration_sec"] == pytest.approx(2.4)


def test_30_day_pruning_logic():
    now = dt.datetime(2027, 1, 2, 12, 0, 0, tzinfo=dt.timezone.utc)
    files = [
        {"id": "1", "name": "feedback_day01_2026-11-15.json", "createdTime": "2026-11-15T10:00:00Z"},  # 48d old -> prune
        {"id": "2", "name": "feedback_day10_2026-12-01.json", "createdTime": "2026-12-01T10:00:00Z"},  # 32d old -> prune
        {"id": "3", "name": "feedback_day20_2026-12-20.json", "createdTime": "2026-12-20T10:00:00Z"},  # 13d old -> keep
        {"id": "4", "name": "feedback_day23_2027-01-01.json", "createdTime": "2027-01-01T10:00:00Z"},  # 1d old -> keep
        {"id": "5", "name": "notes.txt", "createdTime": "2025-01-01T10:00:00Z"},  # non-feedback -> ignore
    ]
    expired = audit.find_expired_feedback_files(files, now_utc=now, retention_days=30)
    expired_ids = [f["id"] for f in expired]
    assert expired_ids == ["1", "2"]


def test_recurring_bug_gate_escalation():
    now_str = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    reports = [
        {
            "episode": "day21_cycle",
            "timestamp_utc": now_str,
            "issues_found": [
                {"severity": "critical", "auto_rule": "sync_drift_gt_0_25s", "message": "Drift 0.42s"},
                {"severity": "warning", "auto_rule": "outro_too_long", "message": "Outro 8.1s"},
            ],
        },
        {
            "episode": "day22_merge",
            "timestamp_utc": now_str,
            "issues_found": [
                {"severity": "critical", "auto_rule": "sync_drift_gt_0_25s", "message": "Drift 0.35s"},
                {"severity": "warning", "auto_rule": "lufs_out_of_range", "message": "-19.2 LUFS"},
            ],
        },
        {
            "episode": "day23_tree",
            "timestamp_utc": now_str,
            "issues_found": [
                {"severity": "warning", "auto_rule": "outro_too_long", "message": "Outro 7.4s"},
            ],
        },
    ]
    analysis = gate.analyze_feedback_reports(reports, recurring_threshold=2)
    assert analysis["total_reports"] == 3
    recurring_rules = {r["auto_rule"] for r in analysis["recurring_issues"]}
    assert recurring_rules == {"sync_drift_gt_0_25s", "outro_too_long"}
    blocker_rules = {b["auto_rule"] for b in analysis["critical_blockers"]}
    assert blocker_rules == {"sync_drift_gt_0_25s"}

    checklist = gate.format_regression_checklist(analysis)
    assert "[BLOCKING]" in checklist
    assert "sync_drift_gt_0_25s" in checklist
    assert "outro_too_long" in checklist


def test_compliance_catches_slang_raw_arrow_and_stale_labels():
    ep = {
        "id": "day99_test",
        "youtube": {"title": "Test A -> B", "description": "Clean desc"},
        "instagram": {"caption": "Clean caption"},
        "steps": [
            {"id": "s1", "scene": "hook", "narration": "Yo guys, aaj Array seekhte hain!"},
            {"id": "s2", "scene": "complexity_race", "narration": "Fast.", "complexity": {"bars": [{"label": "Bad"}]}},
        ],
    }
    timeline = {"episode": {"id": "day99_test", "arrayLabel": "SORTED ARRAY"}, "steps": ep["steps"]}
    metrics, issues = audit.analyze_compliance(ep, timeline)
    rules = {i["auto_rule"] for i in issues}
    assert "banned_slang" in rules
    assert "raw_arrow_in_metadata" in rules
    assert "invalid_complexity_bars" in rules
    assert "stale_hardcoded_label" in rules
    assert "youtube.title" in metrics["raw_arrow_fields"]


def test_trailing_silence_trim_keeps_clean_loop_tail():
    sr = 24000
    speech = np.full(sr * 2, 0.2, dtype=np.float32)
    dead_tail = np.zeros(sr * 2, dtype=np.float32)
    combined = np.concatenate([speech, dead_tail])
    trimmed = gas.trim_trailing_silence(combined, sr, max_tail_sec=0.25)
    assert 2.20 <= len(trimmed) / sr <= 2.30


def test_score_and_pass_calculation():
    score_ok, passed_ok, tips_ok = audit.compute_score_and_improvements(
        [{"severity": "warning", "auto_rule": "lufs_out_of_range", "message": "low", "component": "audio", "timestamp_sec": None}]
    )
    assert score_ok == 92 and passed_ok is True
    assert len(tips_ok) == 1

    score_bad, passed_bad, _ = audit.compute_score_and_improvements(
        [{"severity": "critical", "auto_rule": "audio_clipping", "message": "clip", "component": "audio", "timestamp_sec": None}]
    )
    assert score_bad == 75 and passed_bad is False
