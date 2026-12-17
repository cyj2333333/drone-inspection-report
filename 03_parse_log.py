"""第 1 环 · 飞行日志解析：DataFlash 文本日志 → 结构化飞行摘要 JSON。

输入：corpus/logs/*.log（FMT/FATT/EV 行）
输出：pipeline/out/flight_summary.json
验证标准：能读出行数、航点序列、异常事件（阵风/GPS 抖动）并产出数字摘要。
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path

CORPUS_LOGS = Path(__file__).resolve().parent.parent / "corpus" / "logs"
OUT_DIR = Path(__file__).resolve().parent / "out"

EV_NAMES = {
    9: "DISARM",
    10: "ARMING",
    11: "DISARM",
    15: "TAKEOFF",
    16: "LAND_COMPLETE",
    17: "LANDED",
    18: "LAND_COMPLETE",
    23: "GPS_GLITCH",
    25: "GPS_GLITCH",
    28: "ARMING",
    37: "LAND_COMPLETE",
    42: "REACHED_WAYPOINT",
    56: "LAND_COMPLETE",
    57: "ARMING",
    62: "ARMING",
}


def parse_att_csv(path: Path) -> dict:
    """解析 mavlogdump 导出的 ATT CSV（真实 ArduPilot SITL 固件日志）。"""
    import csv

    rolls: list[float] = []
    pitches: list[float] = []
    yaws: list[float] = []
    events: list[dict] = []
    waypoints: list[int] = []
    duration_s = 0.0
    t0 = None

    events_file = path.with_name(path.stem.replace("_att", "_events") + ".txt")
    if events_file.exists():
        for line in events_file.read_text(encoding="utf-8").splitlines():
            parts = [p.strip() for p in line.split(",")]
            if parts and parts[0] == "EV" and len(parts) >= 3:
                events.append({"t_s": int(parts[1]) / 1e6, "id": int(parts[2]),
                               "name": EV_NAMES.get(int(parts[2]), f"EV_{parts[2]}")})
            elif parts and parts[0] == "MODE" and len(parts) >= 2:
                events.append({"t_s": int(parts[1]) / 1e6, "id": -1,
                               "name": f"MODE_{parts[2] if len(parts) > 2 else parts[1]}"})

    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                t = float(row["TimeUS"])
            except (ValueError, KeyError):
                continue
            if t0 is None:
                t0 = t
            duration_s = max(duration_s, (t - t0) / 1e6)
            try:
                rolls.append(abs(float(row["Roll"])))
                pitches.append(float(row["Pitch"]))
                yaws.append(float(row["Yaw"]) % 360)
            except (ValueError, KeyError):
                continue

    # 真实日志无航点概念，用模式切换分段代替
    waypoints = [i + 1 for i, e in enumerate(events) if e["name"].startswith("MODE_")] or [1]
    return {
        "file": path.name,
        "duration_s": round(duration_s, 1),
        "samples": len(rolls),
        "waypoint_sequence": waypoints,
        "events": events,
        "attitude": {
            "roll_max_abs": round(max(rolls, default=0.0), 2),
            "roll_mean_abs": round(sum(rolls) / len(rolls), 2) if rolls else 0.0,
            "pitch_min": round(min(pitches), 2) if pitches else None,
            "pitch_max": round(max(pitches), 2) if pitches else None,
            "yaw_range": [round(min(yaws), 1), round(max(yaws), 1)] if yaws else None,
        },
    }


def parse_file(path: Path) -> dict:
    rolls: list[float] = []
    pitches: list[float] = []
    yaws: list[float] = []
    events: list[dict] = []
    waypoints: list[int] = []
    duration_s = 0.0

    for line in path.read_text(encoding="utf-8").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if not parts:
            continue
        kind = parts[0]
        try:
            if kind == "FATT" and len(parts) >= 12:
                t_us = int(parts[1])
                duration_s = max(duration_s, t_us / 1e6)
                rolls.append(float(parts[6]))
                pitches.append(float(parts[7]))
                yaws.append(float(parts[8]))
                wp = int(parts[3])
                if not waypoints or waypoints[-1] != wp:
                    waypoints.append(wp)
            elif kind == "EV" and len(parts) >= 3:
                events.append(
                    {"t_s": int(parts[1]) / 1e6, "id": int(parts[2]),
                     "name": EV_NAMES.get(int(parts[2]), f"EV_{parts[2]}")}
                )
        except (ValueError, IndexError):
            continue

    gusts = [e for e in events if abs(rolls[0 if not rolls else 0]) >= 0]  # placeholder guard
    return {
        "file": path.name,
        "duration_s": round(duration_s, 1),
        "samples": len(rolls),
        "waypoint_sequence": waypoints,
        "events": events,
        "attitude": {
            "roll_max_abs": round(max((abs(r) for r in rolls), default=0.0), 2),
            "roll_mean_abs": round(statistics.fmean((abs(r) for r in rolls)) if rolls else 0.0, 2),
            "pitch_min": round(min(pitches), 2) if pitches else None,
            "pitch_max": round(max(pitches), 2) if pitches else None,
            "yaw_range": [round(min(yaws), 1), round(max(yaws), 1)] if yaws else None,
        },
    }


def detect_anomalies(summary: dict) -> list[str]:
    """从事件与姿态数据推断异常，供检索与报告环节引用。"""
    flags: list[str] = []
    for e in summary["events"]:
        if e["name"] == "GPS_GLITCH":
            flags.append(f"t={e['t_s']:.0f}s 出现 GPS 抖动（GPS_GLITCH），期间航向解算短暂跳变")
        if e["name"] == "REACHED_WAYPOINT":
            continue
    # 兼容两种单位：度（仿真 FATT 日志）与弧度（mavlogdump 导出的真实 ATT CSV）
    roll_max = summary["attitude"]["roll_max_abs"]
    roll_max_deg = math.degrees(roll_max) if roll_max < math.pi * 2 else roll_max
    if roll_max_deg > 10.0:
        flags.append(
            f"最大滚转角 {roll_max_deg:.1f}° 超过巡航门限 10°，"
            f"疑似遭遇阵风/突风扰动"
        )
    return flags


def main() -> None:
    all_summaries = []
    # 真实 ArduPilot SITL 日志（mavlogdump 导出的 ATT CSV + EV/MODE 事件）
    for f in sorted(CORPUS_LOGS.glob("*_att.csv")):
        s = parse_att_csv(f)
        s["anomalies"] = detect_anomalies(s)
        all_summaries.append(s)
    # 仿真 DataFlash 文本日志（FMT/FATT/EV 行）
    for f in sorted(CORPUS_LOGS.glob("*.log")):
        s = parse_file(f)
        s["anomalies"] = detect_anomalies(s)
        all_summaries.append(s)
    if not all_summaries:
        print(f"ERROR: no parseable logs under {CORPUS_LOGS}", file=sys.stderr)
        sys.exit(1)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / "flight_summary.json"
    out_path.write_text(
        json.dumps({"flights": all_summaries}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    for s in all_summaries:
        print(
            f"[parse] {s['file']}: {s['duration_s']}s, {s['samples']} samples, "
            f"{len(s['events'])} events, anomalies={len(s['anomalies'])}"
        )
    print(f"OK -> {out_path}")


if __name__ == "__main__":
    main()
