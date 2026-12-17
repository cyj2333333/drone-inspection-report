#!/usr/bin/env python
"""驱动已运行的 SITL（TCP 5760）执行解锁→起飞→3航点→降落，退出即落盘 DataFlash 日志。"""
import time
from pymavlink import mavutil

m = mavutil.mavlink_connection('tcp:127.0.0.1:5760', wait_sender=True)
m.wait_heartbeat()
print("HEARTBEAT ok, sysid:", m.target_system)

# 切 GUIDED
m.mav.command_long_send(m.target_system, m.target_component,
    mavutil.mavlink.MAV_CMD_DO_SET_MODE, 0, 1, 4, 0, 0, 0, 0, 0)  # 1=custom, 4=GUIDED
time.sleep(1)

# 解锁
m.mav.command_long_send(m.target_system, m.target_component,
    mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM, 0, 1, 0, 0, 0, 0, 0, 0)
print("arm sent")
time.sleep(2)

# 起飞 20m
m.mav.command_long_send(m.target_system, m.target_component,
    mavutil.mavlink.MAV_CMD_NAV_TAKEOFF, 0, 0, 0, 0, 0, 0, 0, 20)
print("takeoff sent")

# 每 10 秒发一个前飞目标点（GUIDED goto）
for i in range(1, 4):
    time.sleep(10)
    m.mav.set_position_target_global_int_send(
        0, m.target_system, m.target_component,
        mavutil.mavlink.MAV_FRAME_GLOBAL_RELATIVE_ALT_INT,
        0b0000111111111000,  # pos-only mask
        int((-35.363261 + i*0.0005) * 1e7), int(149.165230 * 1e7), 20,
        0, 0, 0, 0, 0, 0, 0, 0)
    print(f"goto {i} sent")

time.sleep(8)
# 降落
m.mav.command_long_send(m.target_system, m.target_component,
    mavutil.mavlink.MAV_CMD_NAV_LAND, 0, 0, 0, 0, 0, 0, 0, 0)
print("land sent")
time.sleep(15)

# 解锁上锁收尾
m.mav.command_long_send(m.target_system, m.target_component,
    mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM, 0, 0, 0, 0, 0, 0, 0, 0)
print("disarm sent")
