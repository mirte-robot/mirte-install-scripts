import crypt  # deprecated since Python 3.11, still there in 3.10 (Ubuntu 22.04)
import datetime
import re
import subprocess

from partition_log import log

# The passwords from machine_config.yaml:
#
#   password: ...            the password of the mirte user, also the password
#                            of the WiFi hotspot (so it cannot be a hash). Only
#                            set while the mirte user still has the default
#                            password of the image (mirte_mirte).
#   root_password_hash: ...  a hash of a root password, made with for example
#                            'openssl passwd -6' (never the password itself).
#                            Only set while root has no password (by default
#                            root has none: use sudo) and the mirte user still
#                            has the default password.
#
# So a robot of which someone chose a password cannot be taken over by putting
# another password on its SD card. Note: someone with the SD card can still do
# anything as root, for example with a custom script; this only prevents
# taking over a robot by accident.
#
# After use, the value is removed from machine_config.yaml, and it is never
# printed or logged.

default_password = "mirte_mirte"  # of the mirte user, see create_user.sh
wifi_password_file = "/home/mirte/.wifi_pwd"
# The same rules as the PAM module (pam/storepassword.c) uses for the hotspot
# password: WPA needs 8 to 63 characters.
password_rule = re.compile(r"^[A-Za-z0-9_-]{8,63}$")
hash_rule = re.compile(r"^\$(6|y|5)\$\S+$")  # SHA-512, yescrypt, SHA-256


def set_passwords(configuration, config_file, mount_point):
    # Checked once, before anything is set: both passwords can be in the same
    # machine_config.yaml.
    mirte_has_default = has_default_password()
    password = configuration.get("password")
    if password:
        set_user_password(str(password), mirte_has_default, mount_point)
        remove_from_config(config_file, "password")
    root_hash = configuration.get("root_password_hash")
    if root_hash:
        set_root_password_hash(str(root_hash).strip(), mirte_has_default, mount_point)
        remove_from_config(config_file, "root_password_hash")


def has_default_password():
    current = shadow_hash("mirte")
    return bool(current) and crypt.crypt(default_password, current) == current


def set_user_password(password, mirte_has_default, mount_point):
    if not password_rule.match(password):
        report(
            mount_point,
            "password not set: it should be 8 to 63 characters, only letters, "
            "digits, - and _ (it is also the hotspot password)",
        )
        return
    if not mirte_has_default:
        report(
            mount_point,
            "password not set: the mirte user already has its own password "
            "(change it on the robot with passwd)",
        )
        return
    # Via stdin, so the password is not visible in the list of processes. The
    # output is caught, not printed: the MIRTE PAM module (pam/storepassword.c)
    # prints the new password, which would end up in the journal.
    subprocess.run(
        ["chpasswd"],
        input=f"mirte:{password}\n",
        text=True,
        capture_output=True,
        check=True,
    )
    # no forced password change at the first login: it was chosen on purpose
    subprocess.run(
        ["chage", "--lastday", datetime.date.today().isoformat(), "mirte"],
        capture_output=True,
        check=True,
    )
    with open(wifi_password_file, "w") as file:
        file.write(password)
    subprocess.run(["chown", "mirte:mirte", wifi_password_file])
    report(
        mount_point,
        "password of the mirte user set (the hotspot uses it after a reboot)",
    )


def set_root_password_hash(password_hash, mirte_has_default, mount_point):
    if not hash_rule.match(password_hash):
        report(
            mount_point,
            "root_password_hash not set: it is not a hash (make one with "
            "'openssl passwd -6')",
        )
        return
    if not mirte_has_default:
        report(
            mount_point,
            "root_password_hash not set: only possible while the mirte user "
            "still has the default password",
        )
        return
    # A usable password hash starts with $; no password is '!' or '*'.
    if (shadow_hash("root") or "").startswith("$"):
        report(mount_point, "root_password_hash not set: root already has a password")
        return
    subprocess.run(["usermod", "--password", password_hash, "root"], check=True)
    report(mount_point, "root password set")


def shadow_hash(user):
    with open("/etc/shadow", "r") as file:
        for line in file:
            fields = line.split(":")
            if fields[0] == user:
                return fields[1]
    return None


def remove_from_config(config_file, key):
    subprocess.run(["yq", "-i", f'.{key} = ""', config_file], check=True)


def report(mount_point, message):
    print(message)
    log(mount_point, message)
