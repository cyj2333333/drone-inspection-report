"""生成 SITL 飞行日志样例（ArduPilot DataFlash FMT/FATT 风格，纯文本 CSV 行）。

不依赖 ArduPilot 安装：按 DataFlash 文本格式手写一份带"异常事件"的日志，
供 03_parse_log.py 解析与后续报告生成使用。若本机装有 ArduPilot SITL，
可用 sim_vehicle.py 生成真实 .log 替换本文件（格式兼容 FMT 声明行）。
"""
from __future__ import annotations

import math
import random
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "corpus" / "logs" / "sitl_mission_001.log"


def main() -> None:
    random.seed(42)
    rows: list[str] = []

    # DataFlash FMT 头（文本导出格式）
    rows.append("FMT, 128, 30, FATT, TimeUS,IMU,CTun,CC,DesYaw,Roll,Pitch,Yaw,GyrX,GyrY,GyrZ")
    rows.append("FMT, 129, 25, EV,   TimeUS,Id,Data1,Data2")

    t_us = 0
    # 起飞事件
    rows.append("EV, 100000, 10, 0, 0")          # 10 = Arming
    rows.append("EV, 112000, 15, 0, 0")          # 15 = Takeoff

    wp_total = 6
    for i in range(1, 1201):  # 1200 个采样点 @0.1s = 2 分钟任务
        t_us += 100_000
        t = i * 0.1
        # 正常巡航段：轻微扰动
        wp = min(wp_total, 1 + int(t / 18))      # 每 18 秒到下一个航点
        roll = random.gauss(0.5, 2.0)
        pitch = random.gauss(-2.0, 1.5)
        yaw = (t * 2.5) % 360
        gyrx = random.gauss(0, 0.02)
        gyry = random.gauss(0, 0.02)
        gyrz = random.gauss(0, 0.03)

        # 植入异常：t≈60-65s 阵风（roll 突增）；t≈100s 短时 GPS 抖动（yaw 跳变）
        if 60.0 <= t <= 65.0:
            roll += random.uniform(8.0, 14.0)
            gyry += random.uniform(0.1, 0.2)
        if abs(t - 100.0) < 0.05:
            rows.append(f"EV, {t_us}, 23, 0, 0")   # 23 = GPS Glitch
            yaw = (yaw + 17.0) % 360

        rows.append(
            f"FATT, {t_us}, 1, {wp}, 1, {yaw:.1f}, {roll:.2f}, {pitch:.2f}, "
            f"{yaw:.1f}, {gyrx:.4f}, {gyry:.4f}, {gyrz:.4f}"
        )
        if i % 90 == 0:  # 每 9 秒一个航点到达事件
            rows.append(f"EV, {t_us}, 42, {wp}, 0")  # 42 = Reached Waypoint

    # 降落事件 + 低电量提醒
    rows.append(f"EV, {t_us - 30_000}, 37, 18, 0")   # 37 = Land Complete
    rows.append(f"EV, {t_us}, 9, 0, 0")              # 9 = Disarm

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(rows) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({len(rows)} rows)")


if __name__ == "__main__":
    main()
