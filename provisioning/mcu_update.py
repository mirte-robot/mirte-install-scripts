import asyncio
import hashlib
import json
import os
import subprocess

import yaml

import provisioning_module
from partition_log import log

# Puts the Telemetrix firmware of this image on the MCU (Raspberry Pi Pico)
# when the Pico runs something else: a new Pico, an older version of the
# firmware, or e.g. MicroPython. Switch it off in machine_config.yaml, to keep
# your own firmware on the Pico:
#
#   mcu:
#     update_firmware: false
#
# Three steps, each in its own file:
#   1. mcu_firmware.py (mirte-mcu-check.service) looks early in the boot which
#      firmware the Pico runs, and writes that to result_file.
#   2. This module decides whether an update is needed, and stops the programs
#      that use the Pico.
#   3. run_arduino.sh does the update, the same as when you run it by hand.
#
# What happened is written to logs/provisioning.log, the output of the update to
# logs/mcu_update.log (both on the MIRTE partition).

result_file = "/run/mirte/mcu_firmware"
state_file = os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "store/mcu_update_state.yaml"
)
scripts_dir = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
image_file = os.path.join(
    os.path.dirname(scripts_dir),
    "mirte-telemetrix4rpipico/build/Telemetrix4RpiPico.uf2",
)

# These use the port of the Pico (in the order in which they start at boot)
services = ["mirte-oled-status.service", "mirte-ros.service"]

# When the update keeps failing, stop trying after this many boots, until there
# is another firmware file or the state of the Pico changes.
max_tries = 3

# Why an update is needed (the states of mcu_firmware.py)
reasons = {
    "differs": "the Pico runs another version of the MIRTE firmware",
    "blank": "the Pico is empty",
    "other": "the Pico runs other software",
    "bootloader": "the Pico only has the bootloader",
}


class McuUpdate(provisioning_module.ProvisionModule):
    needs_mount = True

    def start(self, mount_point, loop):
        self.task = None
        result = read_result()
        state = result.get("state")
        print(f"MCU firmware: {result or 'not checked in this boot'}")
        if state == "same":
            forget_tries()
            return
        if not update_enabled(mount_point):
            print("Updating the MCU firmware is switched off in machine_config.yaml")
            return
        if state == "unreachable":
            log(
                mount_point,
                "MCU: the Pico does not answer. If it is a new Pico: connect it "
                "once with a USB cable to the computer of the robot, and reboot",
            )
            return
        if state not in reasons:
            return
        # A USB cable is a new chance when the update over the PCB failed
        tries = count_try(f"{state} ({result.get('route')})")
        if tries > max_tries:
            print(f"The MCU update failed {max_tries} times, not trying again")
            return
        self.task = loop.create_task(self.update(mount_point, result))

    async def update(self, mount_point, result):
        log(mount_point, f"MCU: {reasons[result['state']]}, updating it")
        stopped = [service for service in services if is_active(service)]
        try:
            if stopped:
                await run("systemctl", "stop", *stopped)
            log_file = os.path.join(mount_point, "logs", "mcu_update.log")
            with open(log_file, "w") as file:
                exit_code = await run(*upload_command(result), output=file)
            # Look again, before the services take the port of the Pico
            await run(*as_mirte(f"python3 {scripts_dir}/mcu_firmware.py --save"))
        finally:
            # subprocess and not run(): also when this task is cancelled
            if stopped:
                subprocess.run(["systemctl", "start", "--no-block"] + stopped)
        if read_result().get("state") == "same":
            forget_tries()
            log(mount_point, "MCU: updated, the Pico runs the firmware of this image")
        else:
            log(
                mount_point,
                f"MCU: the update failed (exit code {exit_code}, now: "
                f"{read_result().get('state')}), see logs/mcu_update.log",
            )
            if result["route"] == "uart":
                log(
                    mount_point,
                    "MCU: if this keeps failing, connect the Pico once with a USB "
                    "cable to the computer of the robot, and reboot",
                )

    async def stop(self):
        if self.task is not None and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass


def update_enabled(mount_point):
    config_file = os.path.join(mount_point, "machine_config.yaml")
    if not os.path.isfile(config_file):
        return True
    with open(config_file, "r") as file:
        mcu = (yaml.safe_load(file) or {}).get("mcu") or {}
    # An older machine_config.yaml does not have the setting: on
    return mcu.get("update_firmware") is not False


def upload_command(result):
    command = f"{scripts_dir}/run_arduino.sh upload_pico_{result['route']}"
    # The port: always for uart, and on usb to restart other software than ours
    # into the mode in which it accepts new software.
    if result["route"] == "uart" or result["state"] == "other":
        command += f" {result['port']}"
    return as_mirte(command)


def as_mirte(command):
    # The upload tools are installed for the mirte user, in ~/.local/bin
    path = 'export PATH="$PATH:$HOME/.local/bin"; '
    return ["sudo", "-u", "mirte", "-H", "bash", "-c", path + command]


async def run(*command, output=None):
    process = await asyncio.create_subprocess_exec(
        *command, stdout=output, stderr=subprocess.STDOUT if output else None
    )
    return await process.wait()


def is_active(service):
    # 'activating' as well: e.g. ROS that is waiting to be restarted
    out = subprocess.run(
        ["systemctl", "is-active", service], capture_output=True, text=True
    )
    return out.stdout.strip() in ["active", "activating", "reloading"]


def read_result():
    if not os.path.isfile(result_file):
        return {}
    with open(result_file, "r") as file:
        return json.load(file)


def count_try(state):
    """How many times (this one included) the update was tried for this
    firmware file and this state of the Pico."""
    with open(image_file, "rb") as file:
        image_hash = hashlib.sha256(file.read()).hexdigest()
    tries = {"image": image_hash, "state": state, "tries": 0}
    if os.path.isfile(state_file):
        with open(state_file, "r") as file:
            previous = yaml.safe_load(file) or {}
        if previous.get("image") == image_hash and previous.get("state") == state:
            tries = previous
    tries["tries"] += 1
    with open(state_file, "w") as file:
        yaml.dump(tries, file)
    return tries["tries"]


def forget_tries():
    if os.path.isfile(state_file):
        os.remove(state_file)
