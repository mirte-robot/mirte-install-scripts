#!/usr/bin/env python3
"""Restart a Pico on USB into its USB bootloader (as with the BOOTSEL button).

After this, picotool can put new software on it. picotool can do this itself
for software made with the Pico SDK, such as our firmware, but not for e.g.
MicroPython. Used by run_arduino.sh (upload_pico_usb PORT).

  MicroPython     stop the running program, and ask it to restart
  other software  open the port at 1200 baud: Pico SDK and Arduino programs
                  see that as a request to restart

Usage: pico_bootsel.py PORT
"""
import os
import sys
import time

import serial
from serial.tools import list_ports

MICROPYTHON = (0x2E8A, 0x0005)  # USB vendor and product id


def restart_micropython(port):
    with serial.Serial(port, 115200, timeout=0.5) as conn:
        # Enter, Ctrl+C (2x): stop the program, Ctrl+B: the normal prompt
        conn.write(b"\r\x03\x03\x02")
        time.sleep(0.3)
        conn.write(b"import machine; machine.bootloader()\r")
        conn.flush()
        time.sleep(0.5)


def restart_with_1200_baud(port):
    with serial.Serial(port, 1200) as conn:
        time.sleep(0.3)
        conn.dtr = False


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    port = os.path.realpath(sys.argv[1])
    ids = [(p.vid, p.pid) for p in list_ports.comports() if p.device == port]
    try:
        if MICROPYTHON in ids:
            restart_micropython(port)
        else:
            restart_with_1200_baud(port)
    except OSError as e:  # the port disappears when the Pico restarts: fine
        print(f"{port}: {e}")


if __name__ == "__main__":
    main()
