#!/bin/bash
# Starts the OLED status daemon (tmx_oled_tool) of mirte-oled-status.service.
#
# The daemon reads the OLED settings from the same robot config as ROS (-c),
# see mirte_robot_config.sh. It also watches the power (battery and shutdown
# button, e.g. on the MIRTE Master) while ROS does not run. The daemon finds
# the port of the MCU itself, the same way as ROS (see
# mirte_telemetrix_cpp/include/mirte_telemetrix_cpp/mcu_port.hpp).
#
# Sourcing the whole ROS setup would take up to 15 s at boot, so only what the
# tool needs is set here: its libraries, and the packages it looks up (ROS
# itself, and the default screen script in mirte_telemetrix_cpp).

source "$(dirname "$0")/mirte_robot_config.sh"

export LD_LIBRARY_PATH=$ROS_PREFIX/lib
export AMENT_PREFIX_PATH=$TMX_PREFIX:$ROS_PREFIX
exec "$TMX_PREFIX/lib/mirte_telemetrix_cpp/tmx_oled_tool" -c "$ROBOT_CONFIG"
