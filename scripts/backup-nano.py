"""Read the board in bounded chunks using esptool 4.x, without writing Flash."""
import argparse
import hashlib
import struct
from pathlib import Path
import esptool


def read_windowed(esp, offset, length):
    """Use one in-flight block to avoid overflowing native USB receive buffers."""
    esp.check_command('read flash', esp.ESP_READ_FLASH,
                      struct.pack('<IIII', offset, length, 4096, 1))
    data = bytearray()
    while len(data) < length:
        packet = esp.read()
        if not packet or len(data) + len(packet) > length:
            raise RuntimeError('Invalid Flash read packet')
        data.extend(packet)
        esp.write(struct.pack('<I', len(data)))
    if esp.read() != hashlib.md5(data).digest():
        raise RuntimeError('Flash read checksum mismatch')
    return data

parser = argparse.ArgumentParser()
parser.add_argument('--port', required=True)
parser.add_argument('--output', required=True)
args = parser.parse_args()
output = Path(args.output)
if output.exists():
    raise SystemExit('Refusing to overwrite an existing backup')
output.parent.mkdir(parents=True, exist_ok=True)
esp = esptool.detect_chip(port=args.port, baud=115200)
try:
    esp = esp.run_stub()
    print(f'Flash ID: {esp.flash_id():#x}', flush=True)
    digest = hashlib.sha256()
    with output.open('xb') as stream:
        for offset in range(0, 16 * 1024 * 1024, 64 * 1024):
            data = read_windowed(esp, offset, 64 * 1024)
            if len(data) != 64 * 1024:
                raise RuntimeError(f'Short read at {offset:#x}')
            stream.write(data)
            digest.update(data)
            if offset % (1024 * 1024) == 0:
                print(f'Backed up {offset // 1024 + 64} KiB', flush=True)
    print(f'Complete: {output.stat().st_size} bytes; SHA256={digest.hexdigest()}', flush=True)
finally:
    esp._port.close()
