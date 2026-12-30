# shellcheck shell=bash
# Shows the battery percentage in front of the terminal prompt, e.g.
#   70% mirte@Mirte-D581C8:~$
# in red from the warning percentage down. Sourced from ~/.bashrc (see
# install_ROS2.sh).
#
# The battery comes from /run/mirte/power, written by the power watcher (in
# ROS, or in the OLED status daemon), see mirte_power_check.sh. No battery
# data (e.g. a robot without a battery measurement, or no measurement for 5
# minutes): the normal prompt.

mirte_battery_prompt() {
	local file=/run/mirte/power key value capacity="" updated="" warning="" up
	[ -r "$file" ] || return
	while IFS='=' read -r key value; do
		case $key in
		MIRTE_BATTERY_LEVEL) capacity=$value ;;
		MIRTE_UPDATED) updated=$value ;;
		MIRTE_WARNING_PERCENTAGE) warning=$value ;;
		esac
	done <"$file"
	[ -n "$capacity" ] && [ -n "$updated" ] || return
	read -r up _ </proc/uptime
	[ "${updated%.*}" -ge $((${up%.*} - 300)) ] || return # old data
	if [ -n "$warning" ] && [ "$capacity" -le "${warning%.*}" ]; then
		# red; \001 and \002 tell bash that the color codes take no space
		printf '\001\033[1;31m\002%s%%\001\033[0m\002 ' "$capacity"
	else
		printf '%s%% ' "$capacity"
	fi
}

# Only in an interactive shell (with a prompt), and only once
if [ -n "$PS1" ] && [[ $PS1 != *mirte_battery_prompt* ]]; then
	PS1='$(mirte_battery_prompt)'"$PS1"
fi
