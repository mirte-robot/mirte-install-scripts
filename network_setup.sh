#!/bin/bash
MIRTE_SRC_DIR=${MIRTE_SRC_DIR:-/usr/local/src/mirte}

($MIRTE_SRC_DIR/mirte-install-scripts/services/mirte_auto_dhcp_eth.sh || true) &

sleep 20 # wait some time for wifi driver to not crash.

# wait for wlan0 to be up, with max 30 seconds
TIMEOUT=30
NEXT_WAIT_TIME=0
until [ $NEXT_WAIT_TIME -eq $TIMEOUT ] || ip addr show "wlan0"; do
	echo "waiting for wlan0"
	sleep 1
	let "NEXT_WAIT_TIME=NEXT_WAIT_TIME+1"
done

function start_avahi {
	# Restart avahi-daemon, to clear all previous addresses and hosts
	service avahi-daemon restart && sleep 1

	# Publish avahi (not using daemon since we publish two addresses)
	avahi-publish-address -R mirte.local "$(hostname -I | awk '{print $1}')" &
	avahi-set-host-name "$(cat /etc/hostname)"
	avahi-publish-service "$(cat /etc/hostname)" _mirte._tcp 80 &
	avahi-publish-service "$(cat /etc/hostname)" _arduino._tcp 80 &
}

# This function basically just starts wifi-connect
# only taking some limitations into account
function start_acces_point {
	# remove own connection from nm and killall
	rm -rf /etc/NetworkManager/system-connections/"$(cat /etc/hostname)"*
	sudo killall -9 wifi-connect || /bin/true
	sudo killall -9 blink.sh || /bin/true
	echo "Killed all previous instances"

	# Start wifi-connect (this starts the AP, and uses dnsmasq
	# as DHCP server
	wifi-connect -o 8080 -p "$(cat /home/mirte/.wifi_pwd)" -s "$(cat /etc/hostname)" &

	# Wait until the AP is up
	until [ -f /etc/NetworkManager/system-connections/"$(cat /etc/hostname)".nmconnection ]; do
		sleep .1
		echo " waiting for network"
	done

	# And modify the network in a way that avahi mdns packages will
	# get through
	nmcli con modify "$(cat /etc/hostname)" 802-11-wireless-security.proto wpa
	#    nmcli con modify `cat /etc/hostname` 802-11-wireless-security.group ccmp
	#    nmcli con modify `cat /etc/hostname` 802-11-wireless-security.pairwise ccmp
	# generate a random channel, can even change to 5Ghz if wanted, then check how to find a correct channel
	nmcli c modify "$(cat /etc/hostname)" 802-11-wireless.band bg 802-11-wireless.channel "$(shuf -i 1-11 -n 1)"
	nmcli con down "$(cat /etc/hostname)"
	nmcli con up "$(cat /etc/hostname)"

	# Start all avahi addresses and services
	start_avahi

	# Blink ssid-ID
	UNIQUE_ID=$(cat /etc/hostname | cut -c7-12)
	$MIRTE_SRC_DIR/mirte-install-scripts/blink.sh $UNIQUE_ID &
}

function check_connection {
	# Remove my own networks
	sudo rm /etc/NetworkManager/system-connections/"$(cat /etc/hostname)".*

	# Only look for networks if you already connected to one
	nr=$(ls /etc/NetworkManager/system-connections/ | wc -l)
	if [ "$nr" -gt 0 ]; then
		# Wait for a connection with a known ssid (timeout 10 seconds)
		nmcli device set wlan0 autoconnect yes
		TIMEOUT=25
		NEXT_WAIT_TIME=0
		until [ $NEXT_WAIT_TIME -eq $TIMEOUT ] || sudo nmcli con show --active | grep wlan0; do
			echo "waiting for connection"
			sleep 1
			let "NEXT_WAIT_TIME=NEXT_WAIT_TIME+1"
		done
	fi

	# Get wifi connection if connected
	if sudo nmcli con show --active | grep wlan0; then

		printf 'Connected to wifi connection:'
		nmcli con show --active | grep wlan0
		while [ -z "$(hostname -I)" ]; do
			echo "Waiting for IP address..."
			sleep 1
		done
		echo "Got IP: $(hostname -I)"
		# Blink only the first IPv4 address: blink.sh can only blink digits and
		# dots (not the other addresses, or IPv6 with its colons)
		first_ipv4=$(hostname -I | tr ' ' '\n' | grep -m 1 -E '^[0-9]+(\.[0-9]+){3}$')
		$MIRTE_SRC_DIR/mirte-install-scripts/blink.sh "$first_ipv4" &
		start_avahi
	else
		printf 'No connection found, starting AP with wifi connect\n'
		start_acces_point

		# Restart the whole network process when connection did not take place
		while inotifywait -e modify /etc/NetworkManager/system-connections/"$(cat /etc/hostname)".nmconnection; do echo "hoi"; done
		# TODO: check: mybe this can be enabled again (currently this does not make thesaved wifi peristent
		#      printf "Networkmanager settings changed, restarting wifi-connect\n"
		#      sleep 5 # Give wifi-connect the possibility to change the settings
		#      sudo killall -9 wifi-connect || /bin/true
		#      nmcli con down `cat /etc/hostname`
		#      iw dev wlan0 scan | grep SSID
		#      nmcli device wifi list
		#      echo "Rescanned networks"
		#      printf "And doing the next thing\n"
		#      check_connection
	fi
}

function check_ssh_host_keys() {
	# Sometimes these files are empty after first boot and ssh won't work.
	# This will check the files for size and regenerate them when one of them is empty
	# Similar issues: https://github.com/NixOS/nixpkgs/issues/98842 and https://forum.armbian.com/topic/12934-ssh-host-keys-not-generated/
	if
		file_empty "/etc/ssh/ssh_host_ecdsa_key" || file_empty "/etc/ssh/ssh_host_ecdsa_key.pub" ||
			file_empty "/etc/ssh/ssh_host_ed25519_key" || file_empty "/etc/ssh/ssh_host_ed25519_key.pub" ||
			file_empty "/etc/ssh/ssh_host_rsa_key" || file_empty "/etc/ssh/ssh_host_rsa_key.pub"
	then
		echo "Regenerating ssh host keys and restarting sshd"
		ssh-keygen -A
		systemctl restart sshd
	fi

}
function file_empty() {
	FILE=$1
	if [[ ! -s $FILE ]]; then
		echo $FILE is empty
		return 0 # true
	fi
	return 1 # false

}

sudo ln -s /run/systemd/resolve/resolv.conf /etc/resolv.conf || true

# The name of the robot (and of its access point) is set early in the boot by
# services/mirte_hostname.sh (mirte-hostname.service).

check_ssh_host_keys

$MIRTE_SRC_DIR/mirte-install-scripts/usb_ethernet.sh

check_connection

# This should run forever, otherwise systemd will shut it down
sleep infinity
