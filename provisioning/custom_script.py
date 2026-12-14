import asyncio
import datetime
import hashlib
import os
import subprocess

import yaml

import provisioning_module

# Runs your own shell script from the MIRTE partition, as root, after all the
# other provisioning modules. Set in machine_config.yaml:
#
#   script:
#     file: scripts/setup.sh  # path on the MIRTE partition; empty = no script
#     run: on_change          # once | on_change | every_boot
#     needs_internet: false   # true = first wait until the internet can be reached
#
# The script runs in its own systemd unit (mirte-provisioning-script), so it
# does not block provisioning: see it with
#   systemctl status mirte-provisioning-script
# Its output is written to logs/<script name>.log on the MIRTE partition, so
# you can read it on your own computer as well.
#
# A run only counts when the script exits with 0: a failed script is tried
# again at the next boot.

state_file = os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "store/script_state.yaml"
)
unit_name = "mirte-provisioning-script"
run_dir = "/run/mirte-provisioning"
run_modes = ["once", "on_change", "every_boot"]
internet_check_interval = 10  # seconds


class ScriptConfig(provisioning_module.ProvisionModule):
    needs_mount = True

    def start(self, mount_point, loop):
        self.task = None
        config_file = os.path.join(mount_point, "machine_config.yaml")
        if not os.path.isfile(config_file):
            return
        with open(config_file, "r") as file:
            script = (yaml.safe_load(file) or {}).get("script") or {}
        if not script.get("file"):
            print("No custom script configured")
            return
        run = script.get("run") or "on_change"
        if run not in run_modes:
            print(f"Unknown script run mode {run}, should be one of {run_modes}")
            return
        script_file = os.path.join(mount_point, script["file"])
        if not os.path.isfile(script_file):
            print(f"Custom script {script_file} not found, skipping")
            return
        with open(script_file, "rb") as file:
            content = file.read()
        script_hash = hashlib.sha256(content).hexdigest()
        state = read_state()
        if run == "once" and state.get("hash"):
            print("Custom script already ran once, skipping")
            return
        if run == "on_change" and state.get("hash") == script_hash:
            print("Custom script did not change since its last run, skipping")
            return
        if is_active(unit_name):
            print("Custom script is still running from before, skipping")
            return
        self.task = loop.create_task(
            self.run_script(
                mount_point, script, script_file, content, script_hash, run
            )
        )

    async def run_script(
        self, mount_point, script, script_file, content, script_hash, run
    ):
        if script.get("needs_internet"):
            print("Custom script waits for the internet")
            while not has_internet():
                await asyncio.sleep(internet_check_interval)
            print("Internet found")

        # Scripts written on Windows have \r\n line endings, which bash does not
        # understand: run a copy with \n endings instead.
        os.makedirs(run_dir, exist_ok=True)
        run_file = os.path.join(run_dir, os.path.basename(script_file))
        with open(run_file, "wb") as file:
            file.write(content.replace(b"\r\n", b"\n"))

        log_dir = os.path.join(mount_point, "logs")
        os.makedirs(log_dir, exist_ok=True)
        log_file = os.path.join(log_dir, os.path.basename(script_file) + ".log")
        with open(log_file, "w") as file:
            file.write(
                f"=== {now()} start {script['file']} (run: {run}, "
                f"needs_internet: {bool(script.get('needs_internet'))})\n"
            )

        print(f"Running custom script {script['file']}, output in {log_file}")
        process = await asyncio.create_subprocess_exec(
            "systemd-run",
            f"--unit={unit_name}",
            "--wait",
            "--collect",
            "--quiet",
            f"--property=StandardOutput=append:{log_file}",
            f"--property=StandardError=append:{log_file}",
            # so the script can use files next to it with relative paths
            f"--property=WorkingDirectory={os.path.dirname(script_file)}",
            "/bin/bash",
            run_file,
        )
        exit_code = await process.wait()

        with open(log_file, "a") as file:
            file.write(f"=== {now()} finished with exit code {exit_code}\n")
        print(f"Custom script finished with exit code {exit_code}")
        if exit_code == 0:
            write_state({"hash": script_hash, "last_run": now()})
        else:
            print("Custom script failed: it will be tried again at the next boot")

    async def stop(self):
        # Stops waiting for the internet or for the script to finish. A script
        # that is already running keeps running in its own unit.
        if self.task is not None and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass


def has_internet():
    # NetworkManager's own connectivity check: 'full' means the internet can be
    # reached, not only a network.
    out = subprocess.run(
        ["nmcli", "networking", "connectivity", "check"],
        capture_output=True,
        text=True,
    )
    return out.stdout.strip() == "full"


def is_active(unit):
    return (
        subprocess.run(["systemctl", "is-active", "--quiet", unit]).returncode == 0
    )


def read_state():
    if not os.path.isfile(state_file):
        return {}
    with open(state_file, "r") as file:
        return yaml.safe_load(file) or {}


def write_state(state):
    with open(state_file, "w") as file:
        yaml.dump(state, file)


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
