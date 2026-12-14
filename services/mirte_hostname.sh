#!/bin/bash
# Gives the robot its name, which is also the name of its access point
# (mirte-hostname.service). At every boot:
#   - the name in /etc/mirte/hostname, when it is set there: by the
#     provisioning service (hostname in machine_config.yaml on the MIRTE
#     partition), or by your own script;
#   - otherwise Mirte-XXXXXX with the end of the MAC address of the WiFi. So
#     the name belongs to the robot, also when the SD card is moved to another
#     robot.
# A name set in another way (for example with hostnamectl) is replaced: this
# is logged in the journal and in logs/provisioning.log on the MIRTE partition.
#
# It runs as soon as wlan0 exists: reading the MAC address does not use the
# WiFi driver, so this does not have to wait for the (sometimes flaky) WiFi
# to start, as network_setup.sh does. So the name is right from early in the
# boot, on the OLED and in the terminal. The access point and the .local name
# (network_setup.sh) take the name when they start.

WANTED_FILE=/etc/mirte/hostname
# Changes of the name, for the provisioning service to copy to the log on the
# MIRTE partition (which is not mounted yet this early in the boot)
CHANGES_FILE=/run/mirte/hostname_changes
PLACEHOLDER=Mirte-XXXXXX # the name in the image

current=$(cat /etc/hostname 2>/dev/null)
wanted=$(tr -d '[:space:]' <"$WANTED_FILE" 2>/dev/null)

# A hostname: letters, digits and '-', at most 63 characters, no '-' at the
# start or end
if [ -n "$wanted" ] && ! [[ $wanted =~ ^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$ ]]; then
	reason="'$wanted' (in $WANTED_FILE) is not a valid name: only letters, digits and -, so the name from the MAC address is used"
	echo "$reason"
	mkdir -p "$(dirname $CHANGES_FILE)"
	echo "$reason" >>"$CHANGES_FILE"
	wanted=""
fi

if [ -n "$wanted" ]; then
	name=$wanted
	source="set in $WANTED_FILE"
elif ip addr show "wlan0" 2>/dev/null | grep -q ether; then
	mac=$(ip addr show "wlan0" | awk '/ether/{print $2}')
	UNIQUE_ID=$(echo -n $mac | tr -cd "1-9A-Fa-f" | tail -c 6) # last 6 characters of mac address, without colons or 0s
	name="Mirte-${UNIQUE_ID^^}"
	source="from the MAC address"
elif [ -n "$current" ] && [ "$current" != "$PLACEHOLDER" ]; then
	# No WiFi (yet): keep the name the robot has
	name=$current
	source="no MAC address found, name kept"
else
	# No WiFi and no name yet: a random ID
	UNIQUE_ID=$(tr -cd "1-9A-F" </dev/urandom | head -c 6)
	name="Mirte-$UNIQUE_ID"
	source="no MAC address found, random"
fi

if [ "$name" != "$current" ]; then
	echo "$name" >/etc/hostname
	ln -sf /etc/hostname /etc/ssid
	# And add them to the hosts file (once)
	for host in "$name" mirte "$PLACEHOLDER"; do
		grep -qxF "127.0.0.1 $host" /etc/hosts || echo "127.0.0.1 $host" >>/etc/hosts
	done
	if [ -n "$current" ] && [ "$current" != "$PLACEHOLDER" ]; then
		change="name changed from $current to $name ($source)"
		echo "$change"
		mkdir -p "$(dirname $CHANGES_FILE)"
		echo "$change" >>"$CHANGES_FILE"
	fi
fi

# The running name as well (the terminal prompt uses it), not only after the
# next boot
hostname "$name"
echo "Name: $name ($source)"
