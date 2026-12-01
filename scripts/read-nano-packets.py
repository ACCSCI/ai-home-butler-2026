"""Read-only transfer-size diagnostic using esptool 5.x (RAM stub only)."""
import argparse
import hashlib
from pathlib import Path
import struct
import time
import esptool

parser = argparse.ArgumentParser()
parser.add_argument('--port', required=True)
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--offset', type=lambda value: int(value, 0), default=0)
parser.add_argument('--size', type=lambda value: int(value, 0), default=0x100000)
parser.add_argument('--packet', type=int, default=512)
parser.add_argument('--window', type=int, default=1)
args = parser.parse_args()
if not 1 <= args.packet <= 4096 or not 1 <= args.window <= 64:
    parser.error('packet must be 1..4096 bytes; window must be 1..64 packets')
if args.offset < 0 or args.size <= 0 or args.offset + args.size > 0x1000000:
    parser.error('Read range must stay inside the Nano 16MiB Flash')
if args.output.exists():
    raise SystemExit('Refusing to overwrite output')
esp = esptool.detect_chip(port=args.port, baud=115200)
started = time.monotonic()
try:
    if esp.CHIP_NAME != 'ESP32-S3':
        raise RuntimeError('Unexpected chip; this diagnostic targets the Nano ESP32')
    esp = esp.run_stub()
    esp.flash_id()
    esp._port.timeout = 5
    read_command = esp.ESP_CMDS['READ_FLASH'] if hasattr(esp, 'ESP_CMDS') else esp.ESP_READ_FLASH
    esp.check_command('read flash', read_command,
                      struct.pack('<IIII', args.offset, args.size, args.packet, args.window))
    data = bytearray()
    while len(data) < args.size:
        packet = esp.read()
        if len(packet) != min(args.packet, args.size-len(data)):
            raise RuntimeError(f'Invalid packet length at {len(data):#x}')
        data.extend(packet)
        esp.write(struct.pack('<I', len(data)))
        if len(data) % 0x10000 == 0:
            print(f'Read {len(data):#x}/{args.size:#x}', flush=True)
    if esp.read() != hashlib.md5(data).digest():
        raise RuntimeError('Device transfer MD5 mismatch')
    with args.output.open('xb') as output:
        output.write(data)
    print(f'COMPLETE {len(data)} bytes in {time.monotonic()-started:.1f}s; SHA256={hashlib.sha256(data).hexdigest()}', flush=True)
finally:
    esp._port.close()
