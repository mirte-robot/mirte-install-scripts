import os

import yaml

import provisioning_module

# Your own shell script from the MIRTE partition that runs (as root) when the
# shutdown button is pressed 3 times within 3 seconds. Only on robots with a
# shutdown button and a power watcher in their config, e.g. the MIRTE Master.
# Set in machine_config.yaml:
#
#   button_script:
#     file: scripts/pair_8bitdo.sh  # path on the MIRTE partition; empty = none
#
# This module only writes which script it is (and where its log goes) to
# config_file. mirte_power_check.sh sees the presses and runs the script with
# mirte_button_script.sh (both in mirte-install-scripts/services), at every
# press, from the partition: so a changed script is used right away.
# Its output is written to logs/<script name>.log on the MIRTE partition.

config_file = "/etc/mirte/button_script"


class ButtonScriptConfig(provisioning_module.ProvisionModule):
    needs_mount = True

    def start(self, mount_point, loop):
        config = {}
        machine_config = os.path.join(mount_point, "machine_config.yaml")
        if os.path.isfile(machine_config):
            with open(machine_config, "r") as file:
                config = (yaml.safe_load(file) or {}).get("button_script") or {}
        if not config.get("file"):
            print("No button script configured")
            remove_config()
            return
        script_file = os.path.normpath(os.path.join(mount_point, config["file"]))
        if not os.path.isfile(script_file):
            print(f"Button script {script_file} not found, no button script")
            remove_config()
            return
        log_file = os.path.normpath(
            os.path.join(mount_point, "logs", os.path.basename(script_file) + ".log")
        )
        text = f"MIRTE_BUTTON_SCRIPT={script_file}\nMIRTE_BUTTON_SCRIPT_LOG={log_file}\n"
        if read_config() == text:
            print(f"Button script {config['file']} did not change")
            return
        os.makedirs(os.path.dirname(config_file), exist_ok=True)
        with open(config_file, "w") as file:
            file.write(text)
        print(
            f"Button script set to {config['file']}: press the shutdown button 3 "
            f"times to run it, output in {log_file}"
        )


def read_config():
    if not os.path.isfile(config_file):
        return None
    with open(config_file, "r") as file:
        return file.read()


def remove_config():
    if os.path.isfile(config_file):
        os.remove(config_file)
        print("Button script removed")
