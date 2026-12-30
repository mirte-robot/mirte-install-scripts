#!/bin/bash
# Runs your own button script: started by mirte_power_check.sh when the
# shutdown button is pressed 3 times within 3 seconds (robots with a power
# watcher in their config, e.g. the MIRTE Master). It runs as root in its own
# systemd unit, see it with
#   systemctl status mirte-button-script
#
# Which script is set with button_script in machine_config.yaml on the MIRTE
# partition: provisioning (provisioning/button_script.py) writes the script and
# its log file in CONFIG_FILE. The output of the script goes to that log file
# (logs/<script name>.log on the partition), so you can read it on your own
# computer as well. Every run is added at the end; the log is started again
# when it gets larger than MAX_LOG.
#
# Press the button 3 times again while the script runs to stop it (e.g. when it
# waits for a controller that does not work): mirte_power_check.sh then sends
# the signal USR1 to this script. It stops the script and everything the script
# started itself (not the services that it switched on).
#
# The OLED shows "Running <name>" on the whole screen. The script can show its
# own messages with mirte_oled_message (e.g. "Put the controller in pairing
# mode"). At the end the last message stays for SHOW_END seconds ("<name>
# done" or "failed" if the script showed nothing itself), then the OLED shows
# its normal status screen again (after a stop right away). Only then, 3 presses
# run the script again.

CONFIG_FILE=/etc/mirte/button_script
RUN_DIR=/run/mirte-button-script
MESSAGE_FILE=/run/mirte/oled_message # see mirte_oled_message
SHOW_END=10                          # seconds
STOP_TIME=5                          # seconds to stop, then it is killed
MAX_LOG=1000000                      # bytes

message() {
	echo "OLED: $*"
	mirte_oled_message "$@"
}
end() {
	trap '' USR1 # nothing to stop anymore
	sleep $SHOW_END
	mirte_oled_message --clear
	exit "$1"
}

# Stop the script: it runs in its own process group (see below), so this also
# stops the programs it started
stop_script() {
	kill -TERM -- "-$script_pid" 2>/dev/null
	for _ in $(seq $((STOP_TIME * 10))); do
		kill -0 -- "-$script_pid" 2>/dev/null || return
		sleep 0.1
	done
	kill -KILL -- "-$script_pid" 2>/dev/null
}

stop_asked=false
trap 'stop_asked=true' USR1

# Read only the known keys (the file is not run as a script)
script=""
log=/dev/null
while IFS='=' read -r key value; do
	case $key in
	MIRTE_BUTTON_SCRIPT) script=$value ;;
	MIRTE_BUTTON_SCRIPT_LOG) log=$value ;;
	esac
done <"$CONFIG_FILE"

if [ ! -f "$script" ]; then
	echo "Button script '$script' not found, see button_script in machine_config.yaml"
	message "No button script" "found, see" "machine_config.yaml"
	end 1
fi
name=$(basename "$script" .sh)

# Scripts written on Windows have \r\n line endings, which bash does not
# understand: run a copy with \n endings instead.
mkdir -p "$RUN_DIR"
run_file="$RUN_DIR/$(basename "$script")"
tr -d '\r' <"$script" >"$run_file"

mkdir -p "$(dirname "$log")"
if [ "$(stat -c %s "$log" 2>/dev/null || echo 0)" -gt $MAX_LOG ]; then
	mv "$log" "$log.old"
fi
echo "=== $(date '+%Y-%m-%d %H:%M:%S') start $script (button pressed 3 times)" >>"$log"
message "Running" "$name" "" "Stop: 3x button"
start_message=$(cat "$MESSAGE_FILE" 2>/dev/null)
# In the folder of the script, so it can use files next to it
cd "$(dirname "$script")" || end 1
# In the background, so this script notices a stop right away. set -m gives it
# its own process group.
set -m
bash "$run_file" >>"$log" 2>&1 &
script_pid=$!
set +m
$stop_asked || wait "$script_pid" # ends when the script is done, or at a stop
exit_code=$?
if $stop_asked; then
	stop_script
	echo "=== $(date '+%Y-%m-%d %H:%M:%S') stopped (button pressed 3 times)" >>"$log"
	mirte_oled_message --clear
	exit 0
fi
echo "=== $(date '+%Y-%m-%d %H:%M:%S') finished with exit code $exit_code" >>"$log"

# The script did not show its own message: show how it ended
if [ "$(cat "$MESSAGE_FILE" 2>/dev/null)" = "$start_message" ]; then
	if [ $exit_code -eq 0 ]; then
		message "$name" "done"
	else
		message "$name" "failed ($exit_code)" "see logs/$(basename "$log")" "" "Retry: 3x button in" "the status screen"
	fi
fi
end $exit_code
