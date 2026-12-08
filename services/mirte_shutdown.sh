#!/bin/bash
# set -xe
# Runs at the very start of a shutdown or reboot, on every MIRTE robot: it is
# the ExecStop of mirte-shutdown.service, which nothing has to wait for, while
# ROS is still running (After=mirte-ros.service). The most urgent step first:
#   1. Tell the program that uses the MCU (ROS, or the OLED status daemon):
#      it shows the shutdown message on the OLED right away, and at a
#      shutdown (not a reboot) the power watcher lets the MCU switch the power
#      off once the computer is down (robots with a power board, e.g. the
#      MIRTE Master).
#   2. Stop the motors.
# The reason for the shutdown (e.g. "Battery low") is written by
# mirte_poweroff, the OLED text is made by default_screen.sh (last-words).

# Don't do anything if only this service is stopped
if ! systemctl list-jobs | grep -q -E 'shutdown.target.*start'; then
	echo "shutdown target not active"
	exit
fi

KIND=poweroff
if systemctl list-jobs | grep -q -E 'reboot.target.*start'; then
	echo "reboot target active"
	KIND=reboot
fi

# 1. The program that uses the MCU checks for this file (see
# mirte_telemetrix_cpp/include/mirte_telemetrix_cpp/last_words.hpp and
# power_watcher.hpp).
echo $KIND >/run/mirte/shutting_down

# 2. goes through ROS, which is slower, but the message is already shown. The
# call gets a time limit: a robot without the service (or a call that gets no
# answer) must not hold up the shutdown. When ROS stops, the MCU stops the
# motors anyway.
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

# 2. Stop the base motors (mirte_base_control hardware interface). Only when
# ROS runs: otherwise the call only waits.
if ! systemctl is-active --quiet mirte-ros.service; then
	echo "ROS does not run: no motors to stop"
	exit
fi
timeout 8 ros2 service call "$namespace/mirte_base_control/set_enabled" std_srvs/srv/SetBool "{ data: false }" ||
	echo "Could not stop the motors through ROS"
