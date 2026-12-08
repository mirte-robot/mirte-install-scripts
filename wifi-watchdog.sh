#!/bin/sh
# Reboots the computer right away when the WiFi driver crashes (some
# OrangePi boards). A normal reboot could hang on the crashed driver, so this
# reboots the hard way (sysrq), without a clean shutdown.

dmesg --follow | while read -r line; do
	# OrangePi Zero 1: xradio WSM-ERR: CMD timeout!
	# OrangePi Zero 2: WCN_ERR: dumpmem_rx_callback open
	if echo "$line" | grep -qE "xradio WSM-ERR: CMD timeout!|WCN_ERR: dumpmem_rx_callback open"; then
		echo "CRASH! REBOOT!" >/dev/kmsg
		echo "$line" >>/home/mirte/wifi-watchdog.err
		# Show it on the OLED first: the program that uses the MCU (ROS or the
		# OLED status daemon) sends the last words (logo, "Rebooting...", the
		# reason), as at a normal reboot (see mirte_poweroff and
		# mirte_shutdown.sh). Give it a moment to do so.
		echo "WiFi crashed" >/run/mirte/shutdown_reason
		echo reboot >/run/mirte/shutting_down
		sleep 2
		echo b >/proc/sysrq-trigger
	fi
done
