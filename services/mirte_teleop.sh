#!/bin/bash
# Starts the teleop of mirte-teleop.service: drive the robot (and its arm) with
# a game controller (joy_linux waits until the controller is connected).
#
# Which launch file of mirte_teleop it starts: MIRTE_TELEOP_LAUNCH, which you
# can set in /home/mirte/.mirte_settings.sh, for example
#   export MIRTE_TELEOP_LAUNCH=teleop_joy.launch.py
# Default: the 8BitDo controller over Bluetooth, with the arm on a MIRTE Master.
# Arguments of the launch file can go in MIRTE_TELEOP_ARGS, e.g.
#   export MIRTE_TELEOP_ARGS="connection:=usb"

source "$(dirname "$0")/mirte_ros_type.sh" # MIRTE_TYPE
# The robot user's own settings (ROS domain, middleware, ...), as mirte_ros.sh
source /home/mirte/.mirte_settings.sh
source /home/mirte/mirte_ws/install/setup.bash

if [ -z "$MIRTE_TELEOP_LAUNCH" ]; then
	if [[ $MIRTE_TYPE == "mirte-master" || $MIRTE_TYPE == "mirte_master" ]]; then
		MIRTE_TELEOP_LAUNCH=teleop_joy_mm_arm_8b.launch.py
	else
		MIRTE_TELEOP_LAUNCH=teleop_joy_8b.launch.py
	fi
fi
# exec: ros2 launch gets the stop signal of systemd itself (see the service)
# shellcheck disable=SC2086 # MIRTE_TELEOP_ARGS can be multiple arguments
exec ros2 launch mirte_teleop "$MIRTE_TELEOP_LAUNCH" $MIRTE_TELEOP_ARGS
