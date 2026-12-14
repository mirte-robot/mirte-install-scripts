import datetime
import os

# Writes a line to logs/provisioning.log on the MIRTE partition, so you can see
# what provisioning did by reading the SD card on your own computer.


def log(mount_point, message):
    log_dir = os.path.join(mount_point, "logs")
    os.makedirs(log_dir, exist_ok=True)
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(os.path.join(log_dir, "provisioning.log"), "a") as file:
        file.write(f"{now} {message}\n")
