"""第 3 环 · 报告生成：飞行摘要 + 检索片段 → 本地大模型 → 巡检报告 Markdown。

输入：out/flight_summary.json + 01_ingest_retrieve.py 的检索
输出：out/sample_report.md
依赖：任意 OpenAI 兼容服务，后端由 llm_config.py 决定（默认 localhost:17381 vLLM，model=qwen3.5-9b）。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

from openai import OpenAI

from llm_config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, engine_name

import importlib.util


def _load_ingest():
    spec = importlib.util.spec_from_file_location(
        "ingest_retrieve", Path(__file__).resolve().parent / "01_ingest_retrieve.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


corpus_query = _load_ingest().query

OUT_DIR = Path(__file__).resolve().parent / "out"
SUMMARY = OUT_DIR / "flight_summary.json"
REPORT = OUT_DIR / "sample_report.md"

REPORT_QUERIES = [
    "无人机 飞行 高度 限制 空域",
    "巡检 报告 缺陷 处理 建议",
    "无人机 巡检 异常 阵风 GPS",
]


def build_context(queries: list[str], k: int = 3) -> list[dict]:
    seen: set[str] = set()
    ctx: list[dict] = []
    # 检索目标分流：法规（regulations）与案例（cases）各取 k 条，
    # 避免 MiniLM 跨语域评分时案例文体压过法条（条文用语与查询字面差异大）。
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "ingest_retrieve", Path(__file__).resolve().parent / "01_ingest_retrieve.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    col = mod.get_collection()
    for kind in ("regulations", "cases"):
        for q in queries:
            res = col.query(query_texts=[q], n_results=k, where={"kind": kind})
            for doc, meta, dist in zip(
                res["documents"][0], res["metadatas"][0], res["distances"][0]
            ):
                if doc in seen:
                    continue
                seen.add(doc)
                ctx.append({"text": doc, "source": meta["source"],
                            "kind": meta["kind"], "distance": round(dist, 4)})
    ctx.sort(key=lambda c: c["distance"])
    return ctx


def main() -> None:
    if not SUMMARY.exists():
        print("ERROR: run 03_parse_log.py first", file=sys.stderr)
        sys.exit(1)
    summary = json.loads(SUMMARY.read_text(encoding="utf-8"))
    flight = summary["flights"][0]

    context = build_context(REPORT_QUERIES)
    ctx_text = "\n\n".join(
        f"[{i+1}] ({c['kind']}/{c['source']}) {c['text']}"
        for i, c in enumerate(context)
    )
    print(f"[retrieve] {len(context)} context snippets")

    anomalies_text = "\n".join(f"- {a}" for a in flight["anomalies"]) or "- 无"
    events_text = "\n".join(
        f"- t={e['t_s']:.0f}s {e['name']}"
        for e in flight["events"] if e["name"] != "REACHED_WAYPOINT"
    ) or "- 无"

    prompt = f"""你是低空巡检运维助理。根据下面提供的飞行日志摘要与法规/历史案例片段，撰写一份《无人机巡检飞行报告》。要求：
1. 只使用给定信息，不得编造数据；
2. 结构包含：任务概况 / 飞行姿态统计 / 异常事件分析 / 法规与案例对照 / 结论建议；
3. 引用法规时标注 [编号] 来源；语气专业，输出 Markdown，直接给正文。

== 飞行日志摘要 ==
文件：{flight['file']}
时长：{flight['duration_s']} 秒；采样 {flight['samples']} 点；航点序列 {flight['waypoint_sequence']}
姿态统计：{json.dumps(flight['attitude'], ensure_ascii=False)}
异常推断：
{anomalies_text}
事件时间线（航点到达除外）：
{events_text}

== 法规与历史案例片段 ==
{ctx_text}

现在输出报告正文。"""

    client = OpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY)
    print(f"[generate] calling {LLM_MODEL} @ {LLM_BASE_URL} ...")
    resp = client.chat.completions.create(
        model=LLM_MODEL,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=2000,
        temperature=0.3,
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
    answer = resp.choices[0].message.content or ""
    if "</think>" in answer:
        answer = answer.split("</think>", 1)[1].strip()

    header = (
        f"<!-- 自动生成：{datetime.now().isoformat(timespec='seconds')} | "
        f"model={LLM_MODEL} | engine={engine_name()} -->\n\n"
    )
    REPORT.write_text(header + answer + "\n", encoding="utf-8")
    print(f"OK -> {REPORT} ({len(answer)} chars)")


if __name__ == "__main__":
    main()
