#!/bin/bash
# set -xe
# Runs at the very start of a shutdown or reboot, on every MIRTE robot: it is
# the ExecStop of mirte-shutdown.service, which nothing has to wait for, while
# ROS is still running (After=mirte-ros.service). The most urgent step first:
#   1. Show the shutdown message on the OLED right away.
#   2. Stop the motors.
#   3. Only when shutting down, on robots with a power board (e.g. the MIRTE
#      Master): let the MCU switch the power off.
# The reason for the shutdown (e.g. "Battery low") is written by
# mirte_poweroff, the OLED text is made by default_screen.sh (last-words).

# Don't do anything if only this service is stopped
if ! systemctl list-jobs | grep -q -E 'shutdown.target.*start'; then
	echo "shutdown target not active"
	exit
fi

REBOOT=false
if systemctl list-jobs | grep -q -E 'reboot.target.*start'; then
	echo "reboot target active"
	REBOOT=true
fi

# 1. Show the message: the program that uses the MCU (ROS, or the OLED status
# daemon) checks for this file, and then shows its last words right away (see
# mirte_telemetrix_cpp/include/mirte_telemetrix_cpp/last_words.hpp).
touch /run/mirte/shutting_down

# 2. and 3. go through ROS, which is slower, but the message is already shown.
# Each call gets a time limit: a robot without the service (or a call that
# gets no answer) must not hold up the shutdown. When ROS stops, the MCU stops
# the motors anyway.
# Don't use commands like 'ros2 service list': they start the ros2 daemon,
# which systemd then waits for (30 s) before it continues the shutdown.
source /home/mirte/.bashrc
source /home/mirte/.mirte_settings.sh
source /home/mirte/mirte_ws/install/setup.bash
touch /home/mirte/.shutdown
namespace=""
if [ "$MIRTE_USE_MULTIROBOT" = "true" ]; then
	namespace="/$(cat /etc/hostname | tr '[:upper:]' '[:lower:]' | tr '-' '_')"
fi

# 2. and 3. run at the same time, so a robot without a power board doesn't
# wait for both time limits.

# 2. Stop the base motors (mirte_base_control hardware interface).
(timeout 8 ros2 service call "$namespace/mirte_base_control/set_enabled" std_srvs/srv/SetBool "{ data: false }" ||
	echo "Could not stop the motors through ROS") &

# 3. Only when shutting down, on robots with a power board: the MCU switches
# the power off a while after this call.
if [ "$REBOOT" = "false" ]; then
	(timeout 10 ros2 service call "$namespace/io/power/power_watcher/shutdown" std_srvs/srv/SetBool "{ data: true }" ||
		echo "No power board answered (or none on this robot)") &
fi
wait
