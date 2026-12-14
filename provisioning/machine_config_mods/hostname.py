import os
import re
import socket
import subprocess

from partition_log import log

# The name of the robot, from the 'hostname' key in machine_config.yaml:
#   hostname:          empty: Mirte-XXXXXX from the WiFi MAC address
#   hostname: robot1   this name, on every robot this SD card is in
#
# The name itself is given by services/mirte_hostname.sh (mirte-hostname.service),
# early in every boot, from /etc/mirte/hostname. Provisioning only writes that
# file when the hostname in machine_config.yaml changed, and runs
# mirte-hostname again, so the new name is used right away. Your own script
# can write /etc/mirte/hostname as well, for example to give each robot its
# own name.

wanted_file = "/etc/mirte/hostname"
# changes of the name by mirte_hostname.sh, to copy to logs/provisioning.log
changes_file = "/run/mirte/hostname_changes"
placeholder = "Mirte-XXXXXX"
mac_name = re.compile(r"^Mirte-[1-9A-F]{6}$")


def set_hostname(configuration, prev_configuration, config_file, mount_point):
    hostname = str(configuration.get("hostname") or "").strip()
    current = socket.gethostname()

    # Older provisioning wrote the robot's own name back into
    # machine_config.yaml, so it looked like a name set by the user: empty it
    # once, so the name follows the MAC address again.
    if hostname == placeholder or (
        hostname == current
        and mac_name.match(hostname)
        and not os.path.exists(wanted_file)
    ):
        print(f"Emptying hostname {hostname} in machine_config.yaml (name from MAC)")
        subprocess.run(["yq", "-i", '.hostname = ""', config_file], check=True)
        hostname = ""
    configuration["hostname"] = hostname

    prev = str(prev_configuration.get("hostname") or "").strip()
    setting_changed = hostname != prev or not os.path.exists(wanted_file)
    if setting_changed:
        print(f"Hostname setting changed to '{hostname}'")
        os.makedirs(os.path.dirname(wanted_file), exist_ok=True)
        with open(wanted_file, "w") as file:
            file.write(hostname + "\n" if hostname else "")
        subprocess.run(["systemctl", "restart", "mirte-hostname.service"])

    # Log the changes of the name (also the ones from earlier in the boot, for
    # example a new MAC address after moving the SD card to another robot).
    if os.path.isfile(changes_file):
        with open(changes_file, "r") as file:
            changes = [line.strip() for line in file if line.strip()]
        os.remove(changes_file)
        for change in changes:
            print(change)
            log(mount_point, change)
        if socket.gethostname() != current:
            log(
                mount_point,
                "the hotspot and the .local name use the new name after a reboot",
            )
    if setting_changed:
        name = socket.gethostname()
        source = "set in machine_config.yaml" if name == hostname else "from the MAC address"
        log(mount_point, f"name: {name} ({source})")
