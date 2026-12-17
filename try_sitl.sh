#!/bin/bash
set -u
export PATH=/home/cyj/sitl-env/bin:$PATH
mkdir -p /tmp/sitl_logs && cd /tmp/sitl_logs
timeout 570 python3 /home/cyj/ardupilot/Tools/autotest/sim_vehicle.py \
    -v Copter \
    -S 1 \
    --speedup 4 \
    -l 60 \
    --custom-location=-35.363261,149.165230,584,353 \
    2>&1 | tail -25
echo "exit=$?"
ls -la /tmp/sitl_logs/logs/ 2>/dev/null | tail -5
