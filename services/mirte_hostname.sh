#!/bin/bash
# Gives the robot its name, Mirte-XXXXXX with the end of the MAC address of
# the WiFi, which is also the name of its access point (mirte-hostname.service).
#
# It runs as soon as wlan0 exists: reading the MAC address does not use the
# WiFi driver, so this does not have to wait for the (sometimes flaky) WiFi
# to start, as network_setup.sh does. So the name is right from early in the
# boot, on the OLED and in the terminal.
#
# The name is only changed when it is still the name of the image
# (Mirte-XXXXXX), or a MAC name, not when the user chose another name.

USE_MAC=true
if ! ip addr show "wlan0" 2>/dev/null | grep -q ether; then
	USE_MAC=false
	echo "No MAC address found, using random ID"
fi
if $USE_MAC; then # when using mac for hostname.
	mac=$(ip addr show "wlan0" | awk '/ether/{print $2}')
	UNIQUE_ID=$(echo -n $mac | tr -cd "1-9A-Fa-f" | tail -c 6) # last 6 characters of mac address, without colons or 0s
	MIRTE_SSID="Mirte-$(echo ${UNIQUE_ID^^})"
	echo "Generated SSID: $MIRTE_SSID"
else
	# When no MAC address is found, a random ID is generated
	UNIQUE_ID=$(tr -cd "1-9A-F" </dev/urandom | head -c 6)
	MIRTE_SSID=Mirte-$(echo ${UNIQUE_ID^^})
fi

# Set the SSID if it has not been set before OR
# override when it should be the MAC, except
# when the user has set it manually (ie. everything
# not starting with Mirte-, followed by 6 hex.
if [ ! -f /etc/ssid ] || [[ $(cat /etc/hostname) == "Mirte-XXXXXX" ]] || ($USE_MAC && [[ "$(cat /etc/hostname)" =~ ^Mirte-[1-9A-F]{6}$ ]]); then
	echo "$MIRTE_SSID" >/etc/hostname
	ln -sf /etc/hostname /etc/ssid
	# And add them to the hosts file (once)
	for name in "$MIRTE_SSID" mirte Mirte-XXXXXX; do
		grep -qxF "127.0.0.1 $name" /etc/hosts || echo "127.0.0.1 $name" >>/etc/hosts
	done
fi

# The running name as well (the terminal prompt uses it), not only after the
# next boot
hostname "$(cat /etc/hostname)"
echo "Name: $(hostname)"
