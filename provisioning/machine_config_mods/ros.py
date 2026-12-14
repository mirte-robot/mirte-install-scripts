import os
import subprocess

# ROS settings from the 'ros' key in machine_config.yaml:
#
#   ros:
#     domain_id: 42
#
# With a domain_id the robot is visible on the network (ROS_LOCALHOST_ONLY=0)
# with that ROS_DOMAIN_ID. Without one, nothing is set here and the default of
# ~/.mirte_settings.sh is used (ROS_LOCALHOST_ONLY=1: only on the robot itself).
#
# The settings are written to their own file, owned by provisioning, which is
# sourced at the end of ~/.mirte_settings.sh. So provisioning never changes the
# lines a user wrote there, and the settings are the same for the ROS services,
# the web interface and every terminal.

provisioning_settings_file = "/home/mirte/.mirte_provisioning.sh"
mirte_settings_file = "/home/mirte/.mirte_settings.sh"
source_line = (
    f"if [ -f {provisioning_settings_file} ]; then "
    f"source {provisioning_settings_file}; fi"
)

# The services that source ~/.mirte_settings.sh and use ROS (mirte-ros starts
# both the Pioneer and the Master). try-restart only restarts running ones.
ros_services = ["mirte-ros.service", "mirte-web-interface.service"]

# ROS 2 advises domain IDs 0-101: these are safe on every operating system.
max_domain_id = 101


def set_ros(configuration):
    ros = configuration.get("ros") or {}
    lines = []
    domain_id = ros.get("domain_id")
    if domain_id is not None and domain_id != "":
        try:
            domain_id = int(domain_id)
        except ValueError:
            domain_id = -1
        if 0 <= domain_id <= max_domain_id:
            lines.append(f"export ROS_DOMAIN_ID={domain_id}")
            lines.append("export ROS_LOCALHOST_ONLY=0")
        else:
            print(
                f"Invalid ROS domain_id {ros.get('domain_id')}, should be a number "
                f"from 0 to {max_domain_id}, skipping"
            )
            return

    header = (
        "# Written by the provisioning service from machine_config.yaml (ros:).\n"
        "# Do not edit: change machine_config.yaml on the MIRTE partition instead.\n"
    )
    content = header + "".join(line + "\n" for line in lines)
    add_source_line()
    old_content = read_file(provisioning_settings_file)
    if old_content == content:
        return
    with open(provisioning_settings_file, "w") as file:
        file.write(content)
    subprocess.run(["chown", "mirte:mirte", provisioning_settings_file], check=True)
    # No file yet means no settings yet: only restart when the settings change.
    if (old_content or header) == content:
        return
    print("New ROS settings: " + (", ".join(lines) or "none (localhost only)"))
    print("Restarting the ROS services to use the new settings")
    subprocess.run(["systemctl", "try-restart"] + ros_services)


def add_source_line():
    # Older images do not source the provisioning file yet: add it once.
    settings = read_file(mirte_settings_file)
    if settings is None or source_line in settings:
        return
    with open(mirte_settings_file, "a") as file:
        if settings and not settings.endswith("\n"):
            file.write("\n")
        file.write(
            "# ROS settings from machine_config.yaml (provisioning), keep at the end\n"
        )
        file.write(source_line + "\n")


def read_file(path):
    if not os.path.isfile(path):
        return None
    with open(path, "r") as file:
        return file.read()
