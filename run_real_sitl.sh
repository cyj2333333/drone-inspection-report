#!/bin/bash
# 运行官方预编译 ArduPilot SITL（dronekit 不可用后的可行路径：firmware.ardupilot.org 预编译二进制）
set -u
export PATH=/home/cyj/sitl-env/bin:$PATH
mkdir -p /home/cyj/sitl-run2 && cd /home/cyj/sitl-run2

pkill -f arducopter 2>/dev/null
sleep 1

nohup /home/cyj/sitl-bin/arducopter \
    -S -s 4 -M quad \
    --home -35.363261,149.165230,584,353 \
    --instance 0 \
    > /home/cyj/sitl-run2/arducopter.log 2>&1 &
sleep 4

# MAVProxy 维持心跳与 RC 注入（否则飞控拒绝解锁）
timeout 100 mavproxy.py \
    --master tcp:127.0.0.1:5760 \
    --console --quadcopter \
    2>&1 | tail -3 &
MP_PID=$!

sleep 6
/home/cyj/sitl-env/bin/python /mnt/d/LLM/pipeline/fly_sitl_mission.py 2>&1 | tail -8
wait $MP_PID 2>/dev/null

pkill -f arducopter 2>/dev/null
sleep 2
ls -la /home/cyj/sitl-run2/logs/ | tail -3
