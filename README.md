# 无人机巡检报告生成器

**飞行日志解析 → 法规/案例 RAG 检索 → 本地大模型生成结构化巡检报告**，全链路私有化部署，数据不出本机。

> 面向低空经济地面侧场景：无人机巡检的数据落不了地，往往缺的不是飞机，是"飞完之后的报告"。本项目把飞行日志变成一份**可签发、有法规依据**的巡检报告。

## 30 秒看懂

- **输入**：一份 ArduPilot 飞行日志（SITL 仿真或真机导出均可）
- **处理**：解析飞行事件与姿态统计 → 检索无人机法规与历史巡检案例 → 本地 Qwen 生成报告
- **输出**：结构化巡检报告（任务概况 / 姿态统计 / 异常分析 / 法规对照 / 结论建议），见 [`docs/sample_report.md`](docs/sample_report.md)

**效果样例**（真实生成，非手写）：

> "日志中记录了一次显著的异常事件：系统记录最大滚转角达到 136.4°，远超正常巡航门限（10°）……无人机在 t=179s 切换至 `MODE_GUIDED`，最终于 t=369s 成功执行 `LAND_COMPLETE`。"
>
> "依据《无人驾驶航空器飞行管理暂行条例》第三十一条，本次飞行若属于微型、轻型或小型无人机在适飞空域内作业，无需提出飞行活动申请 [10]。"

![巡检报告成品（docs/sample_report.md 渲染）](docs/report.png)

## 检索过程

12 条上下文片段进入提示词：**法规 7 条 + 历史案例 5 条**，每条都带来源文件和距离分数。
检索按 `regulations` / `cases` 分流各查各的——不这么分，MiniLM 的跨语域评分会让案例文体压过法条。

![检索过程（04_report.py · build_context）](docs/retrieval.png)

## 全链路演示

`run_all.py` 一键跑通（生成样例日志 → 语料入库 62 chunks → 日志解析 → 检索 13 条 → 本地大模型生成报告）：

![全链路演示](docs/demo.gif)

## 架构

数据流一张图看完（下面每个环节都能单独跑）：

```mermaid
flowchart LR
    A["飞行日志<br/>ArduPilot DataFlash"] --> B["解析<br/>03_parse_log.py"]
    B --> C["结构化摘要<br/>事件 · 姿态统计"]
    C --> D["RAG 检索<br/>01_ingest_retrieve.py"]
    D --> E["语料库<br/>无人机法规 + 历史巡检案例"]
    E --> F["生成<br/>04_report.py · server.py"]
    F --> G["巡检报告<br/>Markdown"]
    G --> H["人工复核签发"]
```

这是整条链路：飞完之后日志进来，一份有法规对照的报告出去。

### 目录与部署

```
Windows（应用与展示层）
├── server.py               FastAPI 服务 @17890
│     ├── POST /parse_log    上传日志 → 结构化摘要 JSON
│     ├── POST /report       摘要+检索 → SSE 流式报告
│     ├── GET  /health       服务与引擎状态
│     └── GET  /             Web 展示页（static/index.html）
├── 01_ingest_retrieve.py    chromadb 语料入库 / 检索
├── 03_parse_log.py          飞行日志解析（DataFlash 文本格式）
├── 04_report.py             命令行一键生成（无 Web 也可跑）
├── run_all.py               端到端批量验证
└── corpus/
      ├── regulations/       无人机法规（《无人驾驶航空器飞行管理暂行条例》全文）
      ├── cases/             巡检报告样例（输电线路 / 光伏电站）
      └── logs/              SITL 飞行日志与真机日志样例

WSL2 或 Linux（推理引擎层）
└── vLLM + Qwen3.5-9B（TP=2，双 RTX 3060）@ localhost:17381
      启动：start_vllm_17381.sh
```

Windows 侧通过 `localhost:17381`（OpenAI 兼容 API）调用 vLLM——vLLM 官方仅发布 Linux GPU 轮子，因此用 WSL2 提供 Linux 运行时 + GPU 直通。

## 快速开始

**前置**：Python 3.10+；一个 OpenAI 兼容的推理服务（二选一）

- 方案 A（本项目验证环境）：WSL2 + vLLM + Qwen3.5-9B，`bash start_vllm_17381.sh`，等日志出现 `READY on 17381`
- 方案 B（最省事）：任意 OpenAI 兼容端点（云端 API 或本地 Ollama/llama.cpp），设环境变量即可切换，无需改代码：

```bash
LLM_BASE_URL=http://localhost:8080/v1 LLM_MODEL=qwen2.5-7b-instruct python run_all.py
```

（配置见 `llm_config.py`；不设变量时默认指向方案 A 的 vLLM@17381）

```bash
# 1. 依赖
pip install -r requirements.txt

# 2. 建索引（首次，生成 out/chroma_db）
python 01_ingest_retrieve.py ingest

# 3. 全链路（解析 → 检索 → 生成，输出 out/sample_report.md）
python run_all.py

# 4. 可选：Web 演示
uvicorn server:app --port 17890   # 打开 http://localhost:17890
```

## 路径说明

脚本里的 `/mnt/d/LLM/...`、`D:/LLM/...` 是作者本机路径，**换环境时需自行调整**：

- `01_ingest_retrieve.py` / `04_report.py` 中的语料与输出目录
- `start_vllm_17381.sh` 中的模型权重路径（权重不入库，需自备）
- `run_real_sitl.sh` 中的 SITL 脚本路径

## 已验证的范围

- ✅ 日志解析：120 秒任务、1200+ 采样点、18 个事件、异常识别正确
- ✅ RAG 检索：法规与历史案例片段命中，报告中有来源标注（[3][8][10]…）
- ✅ 生成质量：9B 模型可产出结构化、有法规依据的报告初稿
- ⚠️ 数据来源：以 ArduPilot SITL 仿真日志为主，附带 1 份真机日志样例
- ⚠️ 报告为**初稿**，实际业务应由持证人员复核签发（`docs/sample_report.md` 末尾保留了这一约定）

## 技术栈

Python · chromadb · vLLM（OpenAI 兼容）· FastAPI · ArduPilot SITL · Qwen3.5-9B

## License

MIT
