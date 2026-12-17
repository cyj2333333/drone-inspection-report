"""一键串全链路：生成样例日志 → 解析 → 入库 → 检索 → 本地 Qwen 生成报告。

前置：vLLM 服务已在 localhost:17381 运行（WSL: bash /mnt/d/LLM/pipeline/start_vllm_17381.sh）
本脚本全流程无人工干预；任何一环失败即退出（非零码）。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = sys.executable


def run(cmd: list[str], step: str) -> None:
    print(f"\n===== [{step}] {' '.join(c.replace(str(HERE), '.') for c in cmd)}")
    r = subprocess.run(cmd, cwd=HERE)
    if r.returncode != 0:
        print(f"FAILED at [{step}] (exit {r.returncode})", file=sys.stderr)
        sys.exit(r.returncode)


def main() -> None:
    run([PY, "gen_sample_log.py"], "0 生成样例SITL日志")
    run([PY, "01_ingest_retrieve.py", "ingest"], "1 语料入库")
    run([PY, "03_parse_log.py"], "2 日志解析")
    run([PY, "04_report.py"], "3 检索+生成报告")

    report = HERE / "out" / "sample_report.md"
    if not report.exists() or report.stat().st_size < 500:
        print("FAILED: sample_report.md missing or too small", file=sys.stderr)
        sys.exit(2)
    print(f"\nALL GREEN -> {report}")


if __name__ == "__main__":
    main()
