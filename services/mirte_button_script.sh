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
# The OLED shows "Running <name>" on the whole screen. The script can show its
# own messages with mirte_oled_message (e.g. "Put the controller in pairing
# mode"). At the end the last message stays for SHOW_END seconds ("<name>
# done" or "failed" if the script showed nothing itself), then the OLED shows
# its normal status screen again.

CONFIG_FILE=/etc/mirte/button_script
RUN_DIR=/run/mirte-button-script
MESSAGE_FILE=/run/mirte/oled_message # see mirte_oled_message
SHOW_END=10                          # seconds
MAX_LOG=1000000                      # bytes

message() {
	echo "OLED: $*"
	mirte_oled_message "$@"
}
end() {
	sleep $SHOW_END
	mirte_oled_message --clear
	exit "$1"
}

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
message "Running" "$name"
start_message=$(cat "$MESSAGE_FILE" 2>/dev/null)
# In the folder of the script, so it can use files next to it
cd "$(dirname "$script")" || end 1
bash "$run_file" >>"$log" 2>&1
exit_code=$?
echo "=== $(date '+%Y-%m-%d %H:%M:%S') finished with exit code $exit_code" >>"$log"

# The script did not show its own message: show how it ended
if [ "$(cat "$MESSAGE_FILE" 2>/dev/null)" = "$start_message" ]; then
	if [ $exit_code -eq 0 ]; then
		message "$name" "done"
	else
		message "$name" "failed ($exit_code)" "see logs/$(basename "$log")"
	fi
fi
end $exit_code
