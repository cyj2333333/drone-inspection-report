"""飞行巡检报告服务：把已验证的四环链路暴露为 HTTP API。

端点：
  GET  /health                 服务与推理引擎状态
  POST /parse_log              上传 .log → 结构化飞行摘要 JSON（复用 03_parse_log）
  POST /report                 摘要 + 语料检索 → 流式（SSE）报告 Markdown
  GET  /                       展示页（static/index.html）

启动（Windows 侧）：
  D:/LLM/venv_qwen35/Scripts/python.exe -m uvicorn server:app --port 17890
前置：推理后端由 llm_config.py 决定（默认 vLLM @17381，WSL: bash /mnt/d/LLM/pipeline/start_vllm_17381.sh）
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from openai import OpenAI

from llm_config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, engine_name

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE / "out"
REPORT_QUERIES = [
    "无人机 飞行 高度 限制 空域",
    "巡检 报告 缺陷 处理 建议",
    "无人机 巡检 异常 阵风 GPS",
]


def _load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


parse_mod = _load("parse_log", "03_parse_log.py")
ingest_mod = _load("ingest_retrieve", "01_ingest_retrieve.py")

app = FastAPI(title="UAV Inspection Report Pipeline")
client = OpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY)


@app.get("/health")
def health() -> dict:
    engine_ok = False
    detail = ""
    try:
        models = client.models.list()
        engine_ok = any(m.id == LLM_MODEL for m in models.data)
        detail = f"{engine_name()} ready" if engine_ok else f"{engine_name()} up but model missing"
    except Exception as e:  # 引擎未起属于可恢复状态，健康检查不能 500
        detail = f"engine unreachable: {e.__class__.__name__}"
    return {"status": "ok" if engine_ok else "degraded", "engine": detail}


@app.post("/parse_log")
async def parse_log(file: UploadFile) -> dict:
    if not (file.filename or "").lower().endswith((".log", ".txt")):
        raise HTTPException(415, "expect a DataFlash text log (.log/.txt)")
    tmp = OUT_DIR / f"upload_{file.filename}"
    tmp.write_bytes(await file.read())
    try:
        summary = parse_mod.parse_file(tmp)
        summary["anomalies"] = parse_mod.detect_anomalies(summary)
    finally:
        tmp.unlink(missing_ok=True)
    return summary


def _build_prompt(flight: dict, context: list[dict]) -> str:
    ctx_text = "\n\n".join(
        f"[{i+1}] ({c['kind']}/{c['source']}) {c['text']}"
        for i, c in enumerate(context)
    )
    anomalies = "\n".join(f"- {a}" for a in flight["anomalies"]) or "- 无"
    events = "\n".join(
        f"- t={e['t_s']:.0f}s {e['name']}"
        for e in flight["events"] if e["name"] != "REACHED_WAYPOINT"
    ) or "- 无"
    return f"""你是低空巡检运维助理。根据下面提供的飞行日志摘要与法规/历史案例片段，撰写一份《无人机巡检飞行报告》。要求：
1. 只使用给定信息，不得编造数据；
2. 结构包含：任务概况 / 飞行姿态统计 / 异常事件分析 / 法规与案例对照 / 结论建议；
3. 引用法规时标注 [编号] 来源；语气专业，输出 Markdown，直接给正文。

== 飞行日志摘要 ==
文件：{flight['file']}
时长：{flight['duration_s']} 秒；采样 {flight['samples']} 点；航点序列 {flight['waypoint_sequence']}
姿态统计：{json.dumps(flight['attitude'], ensure_ascii=False)}
异常推断：
{anomalies}
事件时间线（航点到达除外）：
{events}

== 法规与历史案例片段 ==
{ctx_text}

现在输出报告正文。"""


@app.post("/report")
async def report(flight: dict) -> StreamingResponse:
    """入参为 /parse_log 的返回体；返回 SSE 流（data: {chunk}\\n\\n）。"""
    if "file" not in flight or "samples" not in flight:
        raise HTTPException(422, "body must be a /parse_log summary object")

    col = ingest_mod.get_collection()
    context, seen = [], set()
    for kind in ("regulations", "cases"):
        for q in REPORT_QUERIES:
            res = col.query(query_texts=[q], n_results=2, where={"kind": kind})
            for doc, meta, dist in zip(
                res["documents"][0], res["metadatas"][0], res["distances"][0]
            ):
                if doc in seen:
                    continue
                seen.add(doc)
                context.append({"text": doc, "source": meta["source"],
                                "kind": meta["kind"], "distance": round(dist, 4)})
    context.sort(key=lambda c: c["distance"])
    context = context[:12]

    prompt = _build_prompt(flight, context)

    def sse():
        try:
            stream = client.chat.completions.create(
                model=LLM_MODEL,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=2000,
                temperature=0.3,
                stream=True,
                extra_body={"chat_template_kwargs": {"enable_thinking": False}},
            )
            for ev in stream:
                delta = ev.choices[0].delta.content if ev.choices else None
                if delta:
                    yield f"data: {json.dumps({'delta': delta}, ensure_ascii=False)}\n\n"
            yield "data: {\"done\": true}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(sse(), media_type="text/event-stream")


app.mount("/", StaticFiles(directory=HERE / "static", html=True), name="static")
