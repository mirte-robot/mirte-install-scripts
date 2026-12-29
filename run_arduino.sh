#!/bin/bash
# set -x
#TODO: script should have format ./run.sh build|upload] mcu_type
COMMAND=$1
if [ -z "$COMMAND" ]; then
	echo "Usage: $0 build_[mcu] | upload_[mcu]"
	echo "Example: $0 build_nano"
	echo "MCU types: nano, nano_old, pico, stm32"
	echo "upload_pico tries USB, then UART. Only one: upload_pico_usb [port] | upload_pico_uart [port]"
	exit 1
fi

MIRTE_SRC_DIR=${MIRTE_SRC_DIR:-/usr/local/src/mirte}
export INSTALL_ARDUINO_ALL=${INSTALL_ARDUINO_ALL:-false}
source $MIRTE_SRC_DIR/settings.sh || true
PICO_BUILD_LOCATION=$MIRTE_SRC_DIR/mirte-telemetrix4rpipico/build/Telemetrix4RpiPico

# Check if ROS is running
ROS_RUNNING=0
systemctl is-active mirte-ros | grep '^active' &>/dev/null # "inactive" would've also been grepped, so check for active only
if [ $? == 0 ]; then
	ROS_RUNNING=1
fi
echo "ROS_RUNNING: $ROS_RUNNING"
PROJECT="mirte-telemetrix4arduino"
# Stop ROS when uploading new code
STOPPED_ROS=false
if [[ $COMMAND == upload* ]] && [[ $ROS_RUNNING == "1" ]]; then # test for any upload... command
	echo "STOPPING ROS"
	sudo service mirte-ros stop || /bin/true
	STOPPED_ROS=true
fi
# The OLED status daemon would take the port while uploading, stop it as well
# and always start it again afterwards (also when the upload failed).
if [[ $COMMAND == upload* ]] && systemctl -q is-active mirte-oled-status; then
	echo "STOPPING OLED STATUS"
	sudo service mirte-oled-status stop || /bin/true
	trap 'sudo service mirte-oled-status start' EXIT
fi
cd $MIRTE_SRC_DIR/$PROJECT || exit 1

buildpico() {
	if [ "$INSTALL_ARDUINO_ALL" != true ]; then
		echo "Using prebuilt uf2, set INSTALL_ARDUINO_ALL to true to build from source"
		return
	fi
	cd $MIRTE_SRC_DIR/mirte-telemetrix4rpipico || exit 1
	# shellcheck disable=SC2164
	mkdir -p build && cd build
	cmake .. -DCMAKE_BUILD_TYPE=Debug
	make
}

# Shown on the OLED (below the logo) while the MCU is updated, at most 29
# characters, \n is a new line.
MCU_UPDATE_TEXT="Updating MCU\nDon't switch off"

# Send reset_to_bootloader (message id 0x26) to the port, with the text for
# the OLED (older firmware ignores the text).
send_bootloader_reset() {
	local text
	text=$(printf '%b' "$MCU_UPDATE_TEXT")
	local length=$((${#text} + 1)) # message length: message id + text
	printf "$(printf '\\%03o' $length)\046%s" "$text" >"$1"
}

# True if the Telemetrix firmware runs on the port: it answers a firmware
# version request (message id 0x05) with a firmware report (3, 0x05, ...).
# Asks 3 times: right after a reset (e.g. ROS just stopped) the firmware needs
# about 2 seconds before it answers.
firmware_answers() {
	local answer try
	stty -F "$1" 115200 raw -echo
	for try in 1 2 3; do
		exec 3<"$1" # listen before asking
		printf '\001\005' >"$1"
		# cat passes on what it reads right away (head would lose it when stopped)
		answer=$(timeout 1 cat <&3 | od -An -tx1 | tr -d ' \n')
		exec 3<&-
		[[ $answer == *0305* ]] && return 0
	done
	return 1
}

# Upload over the USB port of the Pico. With a port: first restart the software
# on that port into the USB bootloader (BOOTSEL), see pico_bootsel.py. picotool
# can do that itself for our firmware, but not for e.g. MicroPython.
upload_pico_usb() {
	if [ -n "$1" ]; then
		echo "Restarting the Pico on $1 into its USB bootloader"
		python3 $MIRTE_SRC_DIR/mirte-install-scripts/pico_bootsel.py "$1" || true
		sleep 3
	fi
	# This will always upload telemetrix4rpipico.uf2, so no need to pass a file
	# Try a few times: when ROS or the OLED status daemon just stopped, the Pico
	# restarts, and is gone from the USB for a moment.
	local ERR=true try
	for try in 1 2 3; do
		sudo picotool load -f $PICO_BUILD_LOCATION.uf2 && ERR=false && break
		echo "Upload over USB failed (try $try of 3)"
		sleep 2
	done
	sleep 2
	sudo picotool verify -f $PICO_BUILD_LOCATION.uf2 && ERR=false || ERR=true # if verifying is okay, then it's also good
	sleep 2
	# if lsusb has pico boot, then run reboot
	if lsusb | grep -q "Raspberry Pi RP2 Boot"; then
		sudo picotool reboot
	fi
	sleep 3 # the Pico restarts
	! $ERR
}

# Upload through the MIRTE PCB, to the given port or else try all ports.
upload_pico_uart() {
	for port in ${1:-/dev/serial/by-id/*}; do # these are only the usb serial ports, not all the other uart ports.
		port=$(realpath $port)
		# Reboot into the bootloader, only when the firmware runs: the bootloader
		# itself would get out of step from these bytes (e.g. after a failed
		# upload, when the Pico is still in the bootloader).
		if firmware_answers $port; then
			send_bootloader_reset $port
			sleep 3
		else
			echo "No answer from the firmware on $port, the Pico may already be in its bootloader"
		fi
		# try to upload
		ERR=false
		pico_py_serial_flasher $port $PICO_BUILD_LOCATION.elf || ERR=true
		if $ERR; then
			echo "Failed to upload to Pico using pico_py_serial_flash port $port"
		else
			echo "Successfully uploaded to Pico using pico_py_serial_flash port $port"
			return 0
		fi
	done
	return 1
}

# Different build scripts
if [[ $COMMAND == build* ]]; then
	if test "$COMMAND" == "build"; then
		echo "Building all versions, this will take a while and might need internet connection for tools"
		pio run
	elif test "$COMMAND" == "build_nano"; then
		pio run -e nanoatmega328new
	elif test "$COMMAND" == "build_nano_old"; then
		echo "Building non-default mcu, might need internet connection for tools"
		pio run -e nanoatmega328
	elif test "$COMMAND" == "build_pico"; then
		buildpico
	else
		echo "Unknown build command $COMMAND"
		exit 1
	fi
elif [[ $COMMAND == upload* ]]; then
	# Different upload scripts
	if test "$COMMAND" == "upload" || test "$COMMAND" == "upload_stm32"; then
		echo "Uploading to non-default mcu, might need internet connection for tools"
		pio run -e robotdyn_blackpill_f303cc -t upload
	elif test "$COMMAND" == "upload_nano"; then
		pio run -e nanoatmega328new -t upload
	elif test "$COMMAND" == "upload_nano_old"; then
		echo "Uploading to non-default mcu, might need internet connection for tools"
		pio run -e nanoatmega328 -t upload
	elif test "$1" == "upload_pico"; then
		buildpico
		if ! upload_pico_usb; then
			echo "Failed to upload to Pico using picotool, trying using uart"
			upload_pico_uart
			FAILED=$?
			if [ $FAILED -eq 1 ]; then
				echo "Failed to upload using uart."
				echo "Please check the connection and try again"
				echo "Or unplug the Pico, press the BOOTSEL button and plug it in again"
				exit 1
			fi
		fi
	elif test "$1" == "upload_pico_usb"; then
		upload_pico_usb "$2" || exit 1
	elif test "$1" == "upload_pico_uart"; then
		upload_pico_uart "$2" || exit 1
	else
		echo "Unknown upload command $COMMAND"
		exit 1
	fi
else
	echo "Unknown command $COMMAND"
	exit 1
fi

# Start ROS again
if $STOPPED_ROS; then
	sudo service mirte-ros start
	echo "STARTING ROS"
else
	echo "NOT STARTING ROS"
	echo "Start it yourself with 'sudo service mirte-ros start'"
fi
