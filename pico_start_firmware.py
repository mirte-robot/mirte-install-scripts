#!/usr/bin/env python3
"""Make sure the Pico runs its firmware, and not its serial bootloader.

Run this before a program connects to the Pico (e.g. the OLED status daemon at
boot). After a reset, the Pico can stay in its serial bootloader (the part
that receives new firmware). The bootloader starts the firmware by itself
after 30 s without serial traffic, but every byte it receives restarts those
30 s, so a program that keeps trying to connect keeps it in the bootloader.

Steps:
  1. Ask the firmware for its version (Telemetrix, 115200 baud). Answers: done.
  2. Otherwise, check whether the bootloader answers (SYNC -> PICO, 921600
     baud), and if so, ask it to start the firmware (BOOT 0).
  3. Ask the firmware again.

When another program uses the port (e.g. ROS, when the status daemon is
restarted while ROS runs), the firmware runs anyway: then the port is left
alone, as even opening and closing it can reset the Pico.

Only the Pico on the MIRTE PCB has this serial bootloader: it is connected
through a CH340 USB-serial chip. A Pico on USB (e.g. on the MIRTE Master) is
flashed over USB instead, so without a CH340 there is nothing to do, and other
serial devices (e.g. a lidar) are left alone.

Usage: pico_start_firmware.py [PORT]   (default: the port of the CH340)
Exit code 0 when the firmware answers (or the port is in use, or there is no
CH340), 1 otherwise.
"""
import struct
import sys
import time

import serial
from serial.tools import list_ports

FIRMWARE_BAUD = 115200
BOOTLOADER_BAUD = 921600
CH340 = (0x1A86, 0x7523)  # USB vendor and product id


def find_ch340():
    """The port of the first CH340, or None."""
    ports = sorted(p.device for p in list_ports.comports() if (p.vid, p.pid) == CH340)
    return ports[0] if ports else None


def read_for(conn, seconds, done):
    """Read until done(data) is true or the time is up."""
    data = b""
    end = time.monotonic() + seconds
    while time.monotonic() < end and not done(data):
        data += conn.read(64)
        time.sleep(0.01)
    return data


def firmware_answers(port, tries=3):
    """The Telemetrix firmware answers a firmware version request (message
    0x05) with a report that starts with 3, 0x05. Right after a reset it needs
    about 2 seconds, so ask a few times."""
    with serial.Serial(port, FIRMWARE_BAUD, timeout=0, exclusive=True) as conn:
        for _ in range(tries):
            conn.reset_input_buffer()
            conn.write(b"\x01\x05")
            if b"\x03\x05" in read_for(conn, 1.0, lambda d: b"\x03\x05" in d):
                return True
    return False


def start_firmware_from_bootloader(port):
    """If the bootloader answers, ask it to reboot into the firmware.

    The bootloader reads commands of 4 bytes: when it got stray bytes earlier,
    it is out of step, so try again with an extra padding byte each time."""
    with serial.Serial(port, BOOTLOADER_BAUD, timeout=0, exclusive=True) as conn:
        conn.reset_input_buffer()
        for padding in range(4):
            if padding:
                conn.write(b"\x00")
            conn.write(b"SYNC")
            if read_for(conn, 0.3, lambda d: d.endswith(b"PICO")).endswith(b"PICO"):
                conn.write(b"BOOT" + struct.pack("<I", 0))  # 0: not to the bootloader
                conn.flush()
                time.sleep(0.2)
                return True
    return False


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else find_ch340()
    if port is None:
        print("No CH340 (MIRTE PCB), so no serial bootloader: nothing to do")
        return 0
    try:
        answers = firmware_answers(port, tries=1)
    except serial.SerialException as e:
        # exclusive=True: taking the lock (the same as tmx-cpp uses) is the
        # first thing pyserial does, so nothing was sent and no settings
        # changed.
        if "lock" not in str(e):
            raise
        print(f"{port}: in use by another program, so the firmware runs")
        return 0
    if answers:
        print(f"{port}: the firmware runs")
        return 0
    # Wait > 100 ms: the firmware forgets a half received message after that.
    time.sleep(0.2)
    if start_firmware_from_bootloader(port):
        print(f"{port}: the Pico was in its bootloader, asked it to start the firmware")
    elif firmware_answers(port, tries=3):
        # It was still starting (e.g. just reset): fine.
        print(f"{port}: the firmware runs")
        return 0
    else:
        print(f"{port}: no answer from the firmware or the bootloader")
        return 1
    if firmware_answers(port, tries=4):
        print(f"{port}: the firmware runs")
        return 0
    print(f"{port}: no answer from the firmware after leaving the bootloader")
    return 1


if __name__ == "__main__":
    sys.exit(main())
