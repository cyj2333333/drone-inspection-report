#!/bin/bash
# WSL 内启动 vLLM @17381（Qwen3.5-9B，权重在 /mnt/d/LLM/Models/Qwen3.5-9B）
set -u
source /home/cyj/vllm-env/bin/activate
export PATH="/home/cyj/vllm-env/bin:$PATH"

PY_SITE=$(/home/cyj/vllm-env/bin/python -c 'import site; print([p for p in site.getsitepackages() if "site-packages" in p][0])')
for CUDA_LIB in "$PY_SITE/torch/lib" "$PY_SITE/nvidia/nccl/lib" "$PY_SITE/nvidia/cu13/lib" "$PY_SITE/nvidia/cuda_runtime/lib"; do
    [ -d "$CUDA_LIB" ] && export LD_LIBRARY_PATH="$CUDA_LIB:${LD_LIBRARY_PATH:-}"
done
export VLLM_USE_FLASHINFER_SAMPLER=0

pkill -f vllm.entrypoints 2>/dev/null
sleep 2

cd /home/cyj
nohup python -m vllm.entrypoints.openai.api_server \
    --model /mnt/d/LLM/Models/Qwen3.5-9B \
    --served-model-name qwen3.5-9b \
    --tensor-parallel-size 2 \
    --gpu-memory-utilization 0.88 \
    --max-model-len 8192 \
    --max-num-seqs 4 \
    --port 17381 \
    --host 0.0.0.0 \
    --trust-remote-code \
    --enforce-eager \
    --limit-mm-per-prompt '{"image": 0, "video": 0}' \
    > /home/cyj/vllm-17381.log 2>&1 < /dev/null &

echo $! > /home/cyj/vllm-17381.pid
echo "launched pid $(cat /home/cyj/vllm-17381.pid)"

for i in $(seq 1 120); do
    sleep 3
    if curl -sf http://localhost:17381/health >/dev/null 2>&1; then
        echo "READY on 17381"
        exit 0
    fi
    [ $((i % 10)) -eq 0 ] && echo "...$((i*3))s"
done
echo "TIMEOUT - see /home/cyj/vllm-17381.log"
exit 1
