import subprocess
import yaml
import os
from deepdiff import DeepDiff
import nmcli
import asyncio
import socket
import provisioning_module
from machine_config_mods import hostname as machine_config_hostname
from machine_config_mods import passwords as machine_config_passwords
from redact import redact
from machine_config_mods import ap as machine_config_ap
from machine_config_mods import copy_image as machine_config_copy_image
from machine_config_mods import cleanup_overlay as machine_config_cleanup_overlay
from machine_config_mods import shell as machine_config_shell
from machine_config_mods import timezone as machine_config_timezone
from machine_config_mods import ros as machine_config_ros

needs_mount = True


# settings from /mnt/mirte/machine_config.yaml are read
# settings are applied as possible
# some are compared to the ones in ./store/machine_config.yaml to check if they have been changed
# after applying, they are stored in ./store/machine_config.yaml for the next boot.


prev_config_file = os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "store/machine_config.yaml"
)
print(prev_config_file)


class MachineConfig(provisioning_module.ProvisionModule):

    needs_mount = True

    def start(self, mount_point, loop):
        self.stopped = False
        self.config_file = f"{mount_point}/machine_config.yaml"
        if not os.path.isfile(self.config_file):
            print("No machine_config configuration, stopping config provisioning")
            # copy store/machine_config.yaml to /mnt/mirte/machine_config.yaml
            subprocess.run(["cp", prev_config_file, self.config_file], check=True)
        with open(self.config_file, "r") as file:
            configuration = yaml.safe_load(file)
        with open(prev_config_file, "r") as file:
            prev_configuration = yaml.safe_load(
                file
            )  # this file should have all the configuration options
        # passwords only from the SD card itself, never from the store
        sd_configuration = configuration or {}
        configuration = {**prev_configuration, **sd_configuration}
        print(redact(configuration))
        machine_config_hostname.set_hostname(
            configuration, prev_configuration, self.config_file, mount_point
        )
        # the access points need the name, to recognise the robot's own hotspot
        self.hostname = socket.gethostname()
        print(f"Current hostname: {self.hostname}")
        if "access_points" in configuration:
            self.ap_config = machine_config_ap.machine_config_ap(self.hostname, loop)
            self.ap_config.access_points(configuration)
        if "shell" in configuration:
            machine_config_shell.set_shell(configuration)
        machine_config_timezone.set_timezone(configuration, prev_configuration)
        machine_config_ros.set_ros(configuration)
        machine_config_passwords.set_passwords(
            sd_configuration, self.config_file, mount_point
        )
        # machine_config_copy_image.install_system(configuration=configuration)
        self.set_mirte_type(configuration=configuration)
        self.start_cleanup_overlay(configuration=configuration)
        machine_config_cleanup_overlay.cleanup_overlayfs(
            configuration, self.overwrite_main_config
        )
        # todo: if usb is installed with bootable and img, nuke first part of this disk and reboot
        self.store_prev_config(configuration, prev_config_file)

    def start_cleanup_overlay(self, configuration):
        def overwrite_cleanup_overlay_config(configuration, overwrite_key):
            self.overwrite_main_config(configuration, self.config_file, overwrite_key)

        machine_config_cleanup_overlay.cleanup_overlayfs(
            configuration, overwrite_cleanup_overlay_config
        )

    def stop(self):
        if hasattr(self, "ap_config"):
            self.ap_config.stop()

    def overwrite_main_config(self, configuration, config_file, overwrite_key):

        # use yq to update config file
        subprocess.run(
            f"yq -i '.{overwrite_key} = \"{configuration[overwrite_key]}\"' {config_file}",
            shell=True,
            check=True,
        )

        # # read back in the config file, and only overwite that line.
        # with open(config_file, "r") as file:
        #     lines = file.readlines()
        # new_lines = []
        # for line in lines:
        #     if line.startswith(f"{overwrite_key}:"):
        #         new_lines.append(f"{overwrite_key}: {configuration[overwrite_key]}\n")
        #     else:
        #         new_lines.append(line)
        # with open(config_file, "w") as file:
        #     file.writelines(new_lines)

    def store_prev_config(self, configuration, prev_config_file):
        # no passwords in the store (they are only used once), and only its
        # owner (the mirte user, as it is in the git repository) and root can
        # read it: the WiFi passwords of access_points are in it
        configuration = {
            key: value
            for key, value in configuration.items()
            if key not in ["password", "root_password_hash"]
        }
        config_text = yaml.dump(configuration)
        with open(prev_config_file, "w") as file:
            file.writelines(config_text)
        os.chmod(prev_config_file, 0o600)

    def set_mirte_type(self, configuration):
        if "type" not in configuration:
            print("No mirte type specified, skipping")
            return
        mirte_type = configuration["type"]
        # type should be either mirte or mirte_master
        if mirte_type not in ["mirte", "mirte_master"]:
            print(
                f"Unknown Mirte type: {mirte_type}, should be either mirte or mirte_master"
            )
            return
        print(f"Setting Mirte type to {mirte_type}")
        # update ../services/mirte_ros_type.sh to set MIRTE_TYPE
        mirte_ros_type_file = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../services/mirte_ros_type.sh"
        )
        with open(mirte_ros_type_file, "r") as file:
            lines = file.readlines()
        # if already set, then do not change it, otherwise change it
        for i, line in enumerate(lines):
            if line.startswith("export MIRTE_TYPE="):
                if line.strip() == f"export MIRTE_TYPE={mirte_type}":
                    print("Mirte type already set, skipping")
                    return
        with open(mirte_ros_type_file, "w") as file:
            file.write(f"export MIRTE_TYPE={mirte_type}\n")
        print(subprocess.run("sudo systemctl restart mirte-ros.service", check=True))
        print("Mirte type set and service restarted")
