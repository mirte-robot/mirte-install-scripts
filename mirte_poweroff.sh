#!/bin/bash
# Shut the robot down or reboot it, with a reason that the OLED shows, e.g.:
#   mirte_poweroff --reason "Battery low" +2     shut down in 2 minutes
#   mirte_poweroff --reboot --reason "WiFi hangs"
#   mirte_poweroff --cancel                      cancel a planned shutdown
# Without --reason it is a normal shutdown, like "sudo shutdown now". The time
# is passed to shutdown (default: now). The reason is kept in a file in /run,
# which is empty again after every boot; default_screen.sh shows it.
REASON_FILE=/run/mirte/shutdown_reason

usage() {
	echo "Usage: $0 [--reboot] [--reason TEXT] [TIME] | --cancel"
	exit 1
}

reboot=false
reason=""
time="now"
while [ $# -gt 0 ]; do
	case $1 in
	--reboot) reboot=true ;;
	--reason)
		[ $# -ge 2 ] || usage
		reason=$2
		shift
		;;
	--cancel)
		sudo shutdown -c
		rm -f "$REASON_FILE"
		exit
		;;
	-h | --help) usage ;;
	*) time=$1 ;;
	esac
	shift
done

rm -f "$REASON_FILE"
if [ -n "$reason" ]; then
	mkdir -p "$(dirname "$REASON_FILE")" 2>/dev/null
	echo "$reason" >"$REASON_FILE" || echo "Could not save the reason in $REASON_FILE"
fi

if $reboot; then
	sudo shutdown -r "$time"
else
	sudo shutdown -h "$time"
fi
