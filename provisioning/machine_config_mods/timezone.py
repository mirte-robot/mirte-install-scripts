import subprocess

# Sets the timezone of the robot from the 'timezone' key in machine_config.yaml,
# for example "Europe/Amsterdam". The names are the ones from
# 'timedatectl list-timezones'. Empty means: leave the timezone as it is.
#
# Only applied when the value in machine_config.yaml changed since the last
# boot, so a timezone set by hand (sudo timedatectl set-timezone ...) is kept.


def set_timezone(configuration, prev_configuration):
    timezone = configuration.get("timezone")
    if not timezone:
        return
    if timezone == prev_configuration.get("timezone"):
        return
    current = subprocess.run(
        ["timedatectl", "show", "--property=Timezone", "--value"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    if timezone == current:
        print(f"Timezone is already {timezone}, skipping")
        return
    print(f"Setting timezone from {current} to {timezone}")
    # timedatectl checks the name itself and refuses unknown timezones
    out = subprocess.run(
        ["timedatectl", "set-timezone", timezone], capture_output=True, text=True
    )
    if out.returncode != 0:
        print(
            f"Could not set timezone {timezone}: {out.stderr.strip()} "
            "(see 'timedatectl list-timezones' for valid names)"
        )
        return
    print(f"Timezone set to {timezone}")
