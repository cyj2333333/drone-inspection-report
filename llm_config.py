"""LLM 后端配置：改环境变量即可在 vLLM / llama.cpp / Ollama 等任意 OpenAI 兼容后端间切换。

环境变量（均有默认值，不设也能跑）：
  LLM_BASE_URL  默认 http://localhost:17381/v1 （WSL vLLM，本项目验证环境）
  LLM_MODEL     默认 qwen3.5-9b
  LLM_API_KEY   默认 local

示例（切 llama.cpp）：
  LLM_BASE_URL=http://localhost:8080/v1 LLM_MODEL=qwen2.5-7b-instruct python run_all.py
"""
import os

LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "http://localhost:17381/v1")
LLM_MODEL = os.environ.get("LLM_MODEL", "qwen3.5-9b")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "local")


def engine_name() -> str:
    """根据 base_url 推断后端名，用于报告头与日志。"""
    u = LLM_BASE_URL.lower()
    if "17381" in u or "vllm" in u:
        return "vLLM"
    if "llama" in u or ":8080" in u:
        return "llama.cpp"
    if "ollama" in u or "11434" in u:
        return "Ollama"
    return LLM_BASE_URL
