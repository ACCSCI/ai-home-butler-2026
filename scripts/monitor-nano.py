"""Capture a bounded serial boot log, optionally resetting out of ROM mode."""
import argparse
from pathlib import Path
import time
import serial
import esptool

parser = argparse.ArgumentParser()
parser.add_argument('--port', required=True)
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--duration', type=int, default=40)
parser.add_argument('--reset', action='store_true')
parser.add_argument('--command', help='Optional console command sent once after opening the port')
args = parser.parse_args()
if args.output.exists():
    raise SystemExit('Refusing to overwrite existing log')
if args.reset:
    chip = esptool.detect_chip(port=args.port, baud=115200)
    chip.hard_reset()
    chip._port.close()
deadline = time.monotonic() + args.duration
connection = None
command_sent = False
with args.output.open('xb') as log:
    try:
        while time.monotonic() < deadline:
            try:
                if connection is None:
                    connection = serial.Serial(port=None, baudrate=115200, timeout=1)
                    connection.dtr = False
                    connection.rts = False
                    connection.port = args.port
                    connection.open()
                if args.command and not command_sent:
                    connection.write((args.command + '\r\n').encode('utf-8'))
                    command_sent = True
                data = connection.read(connection.in_waiting or 1)
                if data:
                    log.write(data)
                    log.flush()
            except serial.SerialException:
                if connection is not None:
                    connection.close()
                connection = None
                time.sleep(0.5)
    finally:
        if connection is not None:
            connection.close()
print(f'Captured {args.output.stat().st_size} bytes to {args.output}')
