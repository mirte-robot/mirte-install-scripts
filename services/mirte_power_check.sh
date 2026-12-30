#!/bin/bash
# Decides whether the robot has to shut down (mirte-power-check.service), from
# what the power watcher measures. The power watcher runs in the program that
# has the MCU (ROS, or the OLED status daemon while ROS does not run) and
# writes POWER_FILE, see
# mirte_telemetrix_cpp/include/mirte_telemetrix_cpp/power_watcher.hpp.
#
# Shut down when:
#   1. the shutdown button is held for MIRTE_BUTTON_TIME seconds
#   2. the battery is at MIRTE_SHUTDOWN_PERCENTAGE % (or lower) for
#      MIRTE_LOW_TIME seconds (a short dip, e.g. when the motors start, does not count)
#   3. (only a warning, every 5 minutes) the battery is at
#      MIRTE_WARNING_PERCENTAGE % (or lower) for MIRTE_LOW_TIME seconds
#   4. there is no measurement for 15 minutes: something is wrong (ROS and the
#      OLED status daemon do not run, or wrong pins in the config), so for
#      safety. Warns after 5 and 10 minutes.
# And run your own button script (button_script in machine_config.yaml, see
# mirte_button_script.sh) when the shutdown button is pressed BUTTON_PRESSES
# times within BUTTON_PRESSES_WITHIN seconds. While it runs, the same presses
# stop it.
# The battery percentage is the battery level that the OLED and the terminal
# show as well (MIRTE_BATTERY_LEVEL: a running average that only goes down, see
# battery_level.hpp next to power_watcher.hpp).
# The limits come from the power_watcher in the robot config (the yaml),
# through POWER_FILE. The shutdown goes through mirte_poweroff, so the OLED
# shows the reason; at a shutdown the power watcher lets the MCU switch the
# power off.

POWER_FILE=/run/mirte/power
NO_DATA_WARN=300     # seconds: first warning
NO_DATA_WARN_2=600   # seconds: second warning
NO_DATA_SHUTDOWN=900 # seconds: shut down
LOW_WARN_EVERY=300   # seconds: battery low warning
BUTTON_PRESSES=3          # presses that run the button script
BUTTON_PRESSES_WITHIN=3   # seconds, from the first to the last press
BUTTON_SCRIPT_CONFIG=/etc/mirte/button_script # written by provisioning
BUTTON_SCRIPT_UNIT=mirte-button-script
BUTTON_SCRIPT=$(dirname "$(realpath "$0")")/mirte_button_script.sh

# Robots without a power watcher (INA226) in the config: nothing to check.
source "$(dirname "$0")/mirte_robot_config.sh"
if ! grep -qiE '^[[:space:]]*type:[[:space:]]*ina226[[:space:]]*(#.*)?$' "$ROBOT_CONFIG"; then
	echo "No power watcher (INA226) in $ROBOT_CONFIG: nothing to check"
	exit 0
fi

# Seconds since boot, as in POWER_FILE
now() { cut -d' ' -f1 /proc/uptime; }
# Calculations with decimals
calc() { awk "BEGIN { print $* }"; }
less_than() { awk -v a="$1" -v b="$2" 'BEGIN { exit !(a < b) }'; }

read_power_file() {
	POWER_SUPPLY_CAPACITY=""
	MIRTE_BATTERY_LEVEL=""
	MIRTE_UPDATED=""
	MIRTE_BUTTON_PRESSED_SINCE=""
	MIRTE_BUTTON_PRESSES=""
	battery_level=""
	[ -f "$POWER_FILE" ] || return
	# Read only the known keys (the file is not run as a script)
	while IFS='=' read -r key value; do
		case $key in
		POWER_SUPPLY_CAPACITY | MIRTE_BATTERY_LEVEL | MIRTE_UPDATED | MIRTE_BUTTON_PRESSED_SINCE | \
			MIRTE_BUTTON_PRESSES | \
			MIRTE_BUTTON_TIME | MIRTE_LOW_TIME | MIRTE_SHUTDOWN_PERCENTAGE | \
			MIRTE_WARNING_PERCENTAGE)
			printf -v "$key" '%s' "$value"
			;;
		esac
	done <"$POWER_FILE"
	# An older mirte_telemetrix_cpp does not write the battery level: use the
	# percentage of the voltage right now, so the robot still shuts down
	battery_level=${MIRTE_BATTERY_LEVEL:-$POWER_SUPPLY_CAPACITY}
}

# A warning to everyone logged in (terminals), also in the log of the service
warn() {
	echo "$1"
	wall "$1"
}

# Shut down, with the reason (shown on the OLED), if there is one
shut_down() {
	echo "Shutting down (${1:-button})"
	if [ -n "$1" ]; then
		warn "Shutting down: $1"
		mirte_poweroff --reason "$1"
	else
		mirte_poweroff
	fi
	exit 0
}

# Run the button script, or stop it when it runs. It runs as root, in its own
# unit, so this script goes on (e.g. a shutdown while the script runs still works)
run_button_script() {
	if [ ! -f "$BUTTON_SCRIPT_CONFIG" ]; then
		echo "Button pressed $BUTTON_PRESSES times, but there is no button script (button_script in machine_config.yaml)"
		return
	fi
	if systemctl is-active --quiet "$BUTTON_SCRIPT_UNIT"; then
		echo "Button pressed $BUTTON_PRESSES times: stopping the button script"
		# Ignored when the script is done, and only its last message is shown
		sudo systemctl kill --kill-who=main --signal=USR1 "$BUTTON_SCRIPT_UNIT"
		return
	fi
	echo "Button pressed $BUTTON_PRESSES times: running the button script"
	sudo systemd-run --unit="$BUTTON_SCRIPT_UNIT" --collect --quiet "$BUTTON_SCRIPT"
}

# The time of the last measurement that we saw: at boot, the start of this
# script. Not reset when the file has none for a moment (e.g. ROS and the OLED
# status daemon hand the power watcher over to each other).
last_data=$(now)
low_since=""
warning_since=""
low_warned_at=""
warned=0
# The last press that ran the button script: presses from before this script
# started do not count
handled_press=$(now)
while true; do
	# Already shutting down (e.g. by the user): nothing more to decide
	[ -e /run/mirte/shutting_down ] && exit 0

	read_power_file
	time=$(now)
	wait_time=5

	# 1. The button
	if [ -n "$MIRTE_BUTTON_PRESSED_SINCE" ]; then
		left=$(calc "$MIRTE_BUTTON_PRESSED_SINCE + ${MIRTE_BUTTON_TIME:-1} - $time")
		if ! less_than 0 "$left"; then
			shut_down # a normal shutdown: no reason on the OLED
		fi
		wait_time=$left # exactly when the time is up (or when released)
	fi

	# 1b. The button pressed BUTTON_PRESSES times quickly: run or stop the button
	# script.
	# MIRTE_BUTTON_PRESSES has the start of the last presses, oldest first.
	IFS=, read -r -a presses <<<"$MIRTE_BUTTON_PRESSES"
	if [ ${#presses[@]} -ge $BUTTON_PRESSES ]; then
		first=${presses[-$BUTTON_PRESSES]}
		last=${presses[-1]}
		if less_than "$handled_press" "$first" &&
			! less_than "$BUTTON_PRESSES_WITHIN" "$(calc "$last - $first")"; then
			handled_press=$last
			run_button_script
		fi
	fi

	# 2. Battery low, for a while
	if [ -n "$battery_level" ] &&
		! less_than "${MIRTE_SHUTDOWN_PERCENTAGE:-5}" "$battery_level"; then
		low_since=${low_since:-$time}
		if ! less_than "$(calc "$time - $low_since")" "${MIRTE_LOW_TIME:-5}"; then
			shut_down "Battery low"
		fi
	else
		low_since=""
	fi

	# 3. Battery almost empty, for a while: warn, and again every 5 minutes
	if [ -n "$battery_level" ] &&
		! less_than "${MIRTE_WARNING_PERCENTAGE:-10}" "$battery_level"; then
		warning_since=${warning_since:-$time}
		if ! less_than "$(calc "$time - $warning_since")" "${MIRTE_LOW_TIME:-5}" &&
			{ [ -z "$low_warned_at" ] || ! less_than "$(calc "$time - $low_warned_at")" $LOW_WARN_EVERY; }; then
			warn "Battery low ($battery_level%): charge the robot. At ${MIRTE_SHUTDOWN_PERCENTAGE:-5}% it shuts down."
			low_warned_at=$time
		fi
	else
		warning_since=""
		low_warned_at=""
	fi

	# 4. No measurement (since boot, or since the last one)
	[ -n "$MIRTE_UPDATED" ] && last_data=$MIRTE_UPDATED
	age=$(calc "int($time - $last_data)")
	if [ "$age" -ge $NO_DATA_SHUTDOWN ]; then
		shut_down "No battery info"
	elif [ "$age" -ge $NO_DATA_WARN_2 ] && [ $warned -lt 2 ]; then
		warn "No battery info for 10 minutes: shutting down in 5 minutes. Does ROS or mirte-oled-status run? Are the pins of the power_watcher in the config right?"
		warned=2
	elif [ "$age" -ge $NO_DATA_WARN ] && [ $warned -lt 1 ]; then
		warn "No battery info for 5 minutes. Does ROS or mirte-oled-status run? Are the pins of the power_watcher in the config right?"
		warned=1
	elif [ "$age" -lt $NO_DATA_WARN ]; then
		warned=0
	fi

	# Wait until the power watcher writes the file again (every second, and
	# right away when the button changes), or until wait_time is over.
	timeout "$wait_time" inotifywait -qq -e close_write,moved_to "$(dirname "$POWER_FILE")" 2>/dev/null
done
