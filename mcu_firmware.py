#!/usr/bin/env python3
"""Does the MCU (Raspberry Pi Pico) run the firmware that is on this robot?

Usage: mcu_firmware.py [--save]

Finds the Pico, asks which build of the Telemetrix firmware it runs, and
compares that with the firmware file on the robot (Telemetrix4RpiPico.uf2).
It only looks: it never changes the firmware. Prints the result as JSON, and
with --save also writes it to /run/mirte/mcu_firmware, where provisioning
(provisioning/mcu_update.py) reads it to decide whether to update the Pico.

mirte-mcu-check.service runs this early in every boot, as later the OLED
status daemon and ROS use the port of the Pico.

The state in the result:
  same         the Pico runs the firmware of this robot
  differs      it runs another build of the MIRTE firmware (e.g. an older one)
  blank        an empty Pico, or one with BOOTSEL pressed, on USB
  other        a Pico on USB with other software (e.g. MicroPython)
  bootloader   only the serial bootloader works, without a firmware
  unreachable  the MIRTE PCB is there, but the Pico does not answer. Firmware
               can only be sent over the PCB when the Pico has our serial
               bootloader. A new Pico has none: connect it once with a USB
               cable to the computer of the robot.
  busy         another program uses the port
  no_mcu       no Pico found
  no_image     there is no firmware file on this robot
And how to reach the Pico (route): usb, or uart (through the MIRTE PCB).
"""
import binascii
import glob
import json
import os
import struct
import sys
import time

import serial
from serial.tools import list_ports

from pico_start_firmware import (
    CH340,
    FIRMWARE_BAUD,
    read_for,
    start_firmware_from_bootloader,
)

IMAGE = os.path.join(
    os.environ.get("MIRTE_SRC_DIR", "/usr/local/src/mirte"),
    "mirte-telemetrix4rpipico/build/Telemetrix4RpiPico.uf2",
)
RESULT_FILE = "/run/mirte/mcu_firmware"

RASPBERRY_PI = 0x2E8A  # USB vendor id
BOOTSEL = 0x0003  # USB product id of an RP2040 that waits for new software
DEBUG_PROBES = (0x0004, 0x000C)  # a Pico used as programmer: never the MCU

WAIT_FOR_USB = 10  # seconds, for the first USB device to appear

# The firmware can tell which build it is since version 1.4. Never ask an older
# one: for some versions that question means something else.
FIRST_VERSION_WITH_BUILD = (1, 4)

# Where the serial bootloader keeps the header of the firmware (address, size
# and CRC32), in a release and in a debug build. The firmware follows 4 kB later.
IMAGE_HEADERS = (0x10003000, 0x1000A000)
HEADER_SIZE = 0x1000
FLASH_PAGE = 256


def image_builds(uf2_file):
    """The builds (size, CRC32) the Pico can report when it runs this uf2 file.

    There are two: flashed over USB, the header is the one in the file. Over
    UART, the flasher first fills the last flash page with zeros, and makes a
    new header for that."""
    flash = {}
    with open(uf2_file, "rb") as file:
        while len(block := file.read(512)) == 512:
            address, size = struct.unpack_from("<II", block, 12)
            flash[address] = block[32 : 32 + size]
    for header in IMAGE_HEADERS:
        if header not in flash:
            continue
        start, size, crc = struct.unpack_from("<III", flash[header])
        if start != header + HEADER_SIZE:
            continue
        pages = range(start, start + size, FLASH_PAGE)
        data = b"".join(flash.get(p, bytes(FLASH_PAGE)) for p in pages)[:size]
        if binascii.crc32(data) != crc:
            break
        padded = data + bytes(-size % FLASH_PAGE)
        return {(size, crc), (len(padded), binascii.crc32(padded))}
    raise ValueError(f"{uf2_file} is not a (complete) MIRTE firmware file")


def parse_build(data):
    """The (size, CRC32) in an answer to 'feature 5' (the firmware version):
    length, 37, 5, 1, major, minor, size (4 bytes), CRC32 (4 bytes)."""
    start = data.find(b"\x0d\x25\x05\x01")
    if start < 0 or len(data) < start + 14:
        return None
    return struct.unpack_from("<II", data, start + 6)


def ask_firmware(port, tries=3):
    """What runs on this port: (version, build), or None without an answer.
    The build is None when the firmware is too old to tell it."""
    with serial.Serial(port, FIRMWARE_BAUD, timeout=0, exclusive=True) as conn:
        for _ in range(tries):
            conn.reset_input_buffer()
            conn.write(b"\x01\x05")
            data = read_for(
                conn, 1.0, lambda d: 0 <= d.find(b"\x03\x05") <= len(d) - 4
            )
            start = data.find(b"\x03\x05")
            if 0 <= start <= len(data) - 4:
                version = (data[start + 2], data[start + 3])
                build = None
                if version >= FIRST_VERSION_WITH_BUILD:
                    conn.write(b"\x02\x25\x05")
                    build = parse_build(read_for(conn, 1.0, parse_build))
                return version, build
    return None


def usb_picos():
    """Ports of the Picos on USB that run something with a USB serial port."""
    return sorted(
        p.device
        for p in list_ports.comports()
        if p.vid == RASPBERRY_PI and p.pid not in DEBUG_PROBES
    )


def pcb_ports():
    """Ports of the CH340 chips: on the MIRTE PCB it is connected to the Pico."""
    return sorted(p.device for p in list_ports.comports() if (p.vid, p.pid) == CH340)


def pico_in_bootsel():
    """Is there a Pico that waits for new software? It has no serial port."""
    for vendor_file in glob.glob("/sys/bus/usb/devices/*/idVendor"):
        try:
            with open(vendor_file) as vendor:
                if int(vendor.read(), 16) != RASPBERRY_PI:
                    continue
            with open(os.path.join(os.path.dirname(vendor_file), "idProduct")) as f:
                if int(f.read(), 16) == BOOTSEL:
                    return True
        except OSError:  # unplugged in the meantime
            continue
    return False


def compare(port, route, answer, builds):
    version, build = answer
    return {
        "state": "same" if build in builds else "differs",
        "route": route,
        "port": port,
        "version": ".".join(map(str, version)),
    }


def check():
    if not os.path.isfile(IMAGE):
        return {"state": "no_image"}
    builds = image_builds(IMAGE)

    end = time.monotonic() + WAIT_FOR_USB
    while not (usb_picos() or pcb_ports() or pico_in_bootsel()):
        if time.monotonic() > end:
            return {"state": "no_mcu"}
        time.sleep(0.5)

    # A Pico that runs our firmware is the MCU: then leave any other Pico alone
    # (e.g. from a project of a student).
    asked = [(port, "usb") for port in usb_picos()]
    asked += [(port, "uart") for port in pcb_ports()]
    for port, route in asked:
        try:
            answer = ask_firmware(port)
            if answer is None and route == "uart":
                # Maybe it waits in its serial bootloader: start the firmware.
                time.sleep(0.2)
                if start_firmware_from_bootloader(port):
                    answer = ask_firmware(port, tries=4)
                    if answer is None:
                        return {"state": "bootloader", "route": route, "port": port}
        except serial.SerialException as e:
            if "lock" in str(e):
                return {"state": "busy", "route": route, "port": port}
            print(f"{port}: {e}", file=sys.stderr)
            continue
        if answer is not None:
            return compare(port, route, answer, builds)

    if pico_in_bootsel():
        return {"state": "blank", "route": "usb"}
    picos = usb_picos()
    if len(picos) == 1:
        return {"state": "other", "route": "usb", "port": picos[0]}
    if picos:
        print("More than one Pico on USB, which one is the MCU?", file=sys.stderr)
        return {"state": "no_mcu"}
    return {"state": "unreachable", "route": "uart"}


def main():
    result = json.dumps(check())
    print(result)
    if "--save" in sys.argv[1:]:
        with open(RESULT_FILE, "w") as file:
            file.write(result + "\n")


if __name__ == "__main__":
    main()
