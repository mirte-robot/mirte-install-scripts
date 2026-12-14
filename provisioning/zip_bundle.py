import datetime
import os
import shutil
import subprocess

import provisioning_module

# Provisioning files in one zip: put any .zip file in the root of the MIRTE
# partition (for example a teacher's zip with machine_config.yaml, scripts/
# and authorized_keys) and at the next boot it is extracted onto the
# partition, before all other provisioning modules. Files from the zip replace
# the files already on the partition. After it is extracted, the zip is
# removed; what it contained is written to logs/provisioning.log.
#
# A zip made of a folder (for example 'Send to > Compressed folder' on
# Windows) contains that one folder: then the contents of that folder are used.
#
# Several zips are extracted in alphabetical order, so the last one wins.

work_dir = "/run/mirte-provisioning/zip"
# extra folders some zip programs add, which are not provisioning files
ignored = ["__MACOSX"]


class ZipBundle(provisioning_module.ProvisionModule):
    needs_mount = True

    def start(self, mount_point, loop):
        zips = sorted(
            [
                name
                for name in os.listdir(mount_point)
                if name.lower().endswith(".zip")
                and os.path.isfile(os.path.join(mount_point, name))
            ],
            key=str.lower,  # alphabetical, whatever the case of the letters
        )
        for name in zips:
            apply_zip(mount_point, name)


def apply_zip(mount_point, name):
    zip_file = os.path.join(mount_point, name)
    print(f"Extracting provisioning zip {name}")
    shutil.rmtree(work_dir, ignore_errors=True)
    os.makedirs(work_dir)
    # unzip itself refuses paths outside work_dir (like ../)
    out = subprocess.run(
        ["unzip", "-o", "-q", zip_file, "-d", work_dir],
        capture_output=True,
        text=True,
    )
    # exit code 1: extracted, but with warnings (for example a skipped ../)
    if out.returncode not in [0, 1]:
        message = f"could not extract {name}, kept it: {out.stderr.strip()}"
        print(message)
        log(mount_point, message)
        return
    if out.returncode == 1:
        warnings = (out.stdout + out.stderr).strip()
        log(mount_point, f"warnings while extracting {name}: {warnings}")

    source = work_dir
    entries = [entry for entry in os.listdir(work_dir) if entry not in ignored]
    if len(entries) == 1 and os.path.isdir(os.path.join(work_dir, entries[0])):
        print(f"Zip contains one folder ({entries[0]}), using its contents")
        source = os.path.join(work_dir, entries[0])

    files = []
    for root, dirs, filenames in os.walk(source):
        dirs[:] = [d for d in dirs if d not in ignored]
        relative_root = os.path.relpath(root, source)
        target_root = os.path.normpath(os.path.join(mount_point, relative_root))
        os.makedirs(target_root, exist_ok=True)
        for filename in filenames:
            # copyfile: the FAT partition has no owners or permissions
            shutil.copyfile(
                os.path.join(root, filename), os.path.join(target_root, filename)
            )
            files.append(os.path.normpath(os.path.join(relative_root, filename)))
    os.remove(zip_file)
    shutil.rmtree(work_dir, ignore_errors=True)
    subprocess.run(["sync"])
    message = f"extracted and removed {name}: " + ", ".join(sorted(files))
    print(message)
    log(mount_point, message)


def log(mount_point, message):
    log_dir = os.path.join(mount_point, "logs")
    os.makedirs(log_dir, exist_ok=True)
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(os.path.join(log_dir, "provisioning.log"), "a") as file:
        file.write(f"{now} {message}\n")
