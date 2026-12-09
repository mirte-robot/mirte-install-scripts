#!/bin/bash

# check if overlayfs is mounted
if grep -qs 'overlayroot' /proc/mounts; then
	echo "overlayroot is on."
else
	echo "overlayroot is off. Exiting."
	exit 0
fi

# check if /home/mirte/.overlay_expanded file exists
if [ -f /home/mirte/.overlay_expanded ]; then
	echo "Overlay is already expanded."
	exit 0
fi

# get partition of /media/root-rw
DISK_AND_PART=$(realpath /dev/disk/by-label/mirte_root) # always this name

# remove p1 from $DISK_AND_PART
DISK=/dev/$(lsblk -ndo pkname $DISK_AND_PART)

# get number at end of $DISK_AND_PART
PART=$(echo $DISK_AND_PART | grep -o '[0-9]*$')
cat <<EOF | sudo parted ---pretend-input-tty "$DISK" resizepart
$PART
y
100%
EOF
sudo resize2fs "$DISK_AND_PART"

touch /home/mirte/.overlay_expanded # create file to indicate that overlay is expanded, this is stored on the overlay
# Reboot with the reason on the OLED (see mirte_poweroff.sh)
if command -v mirte_poweroff >/dev/null; then
	mirte_poweroff --reboot --reason "SD card resized"
else
	sudo reboot now
fi
