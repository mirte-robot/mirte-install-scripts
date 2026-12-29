#!/bin/bash
# Show your own message on the whole OLED, instead of the normal status screen
# (default_screen.sh in mirte_telemetrix_cpp). For example in a button script
# (mirte_button_script.sh):
#   mirte_oled_message "Put the 8BitDo" "in pairing mode"
#   mirte_oled_message --clear      back to the normal status screen
# Each argument is a line: 7 lines of at most 21 characters (a longer line
# continues on the next line). The OLED shows it at its next update, within a
# few seconds; it works with and without ROS running. Shutting down or
# rebooting still shows its own text.
MESSAGE_FILE=/run/mirte/oled_message

if [ "$1" = "--clear" ]; then
	rm -f "$MESSAGE_FILE"
	exit 0
fi
if [ $# -eq 0 ]; then
	echo "Usage: mirte_oled_message LINE... | --clear"
	exit 1
fi
# Write it in one go (temporary file + rename), so the OLED never shows half
tmp=$(mktemp "$MESSAGE_FILE.XXXXXX") || exit 1
printf '%s\n' "$@" >"$tmp"
chmod 644 "$tmp"
mv "$tmp" "$MESSAGE_FILE"
