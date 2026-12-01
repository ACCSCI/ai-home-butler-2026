"""Read-only esptool 5.x backup, reconnecting for every bounded Flash read.

Each subprocess verifies its transfer checksum. No erase/write commands are used.
Existing runs are never overwritten; incomplete runs retain individually valid blocks.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', required=True)
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--stub-version', choices=['1', '2'], default='2')
    parser.add_argument('--chunk-size', type=lambda value: int(value, 0), default=0x40000)
    parser.add_argument('--timeout', type=int, default=45)
    args = parser.parse_args()
    if args.chunk_size < 0x10000 or args.chunk_size % 0x10000 or 0x1000000 % args.chunk_size:
        parser.error('chunk-size must divide 16MiB and be a multiple of 64KiB')
    args.directory.mkdir(parents=True, exist_ok=False)
    records = []
    started = time.monotonic()

    def read_block(offset, size):
        for attempt in range(1, 3):
            target = args.directory / f'{offset:08x}-{size:06x}-{attempt}.bin'
            command = [sys.executable, '-u', '-m', 'esptool', '--chip', 'esp32s3',
                       '--port', args.port, '--after', 'no-reset', '--stub-version', args.stub_version,
                       'read-flash', '--no-progress', hex(offset), hex(size), str(target)]
            with (target.with_suffix('.log')).open('w', encoding='utf-8') as log:
                process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
                try:
                    code = process.wait(timeout=args.timeout)
                except subprocess.TimeoutExpired:
                    subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                                   capture_output=True, check=False)
                    process.wait()
                    code = -1
            if code == 0 and target.exists() and target.stat().st_size == size:
                record = {'offset': offset, 'size': size, 'file': target.name,
                          'sha256': hashlib.sha256(target.read_bytes()).hexdigest()}
                records.append(record)
                print(f'OK {offset:#010x} + {size:#x}; elapsed {time.monotonic()-started:.1f}s', flush=True)
                return
            print(f'RETRY {offset:#010x} size={size:#x} attempt={attempt} code={code}', flush=True)
        if size > 0x10000:
            print(f'SPLIT {offset:#010x} into 64KiB reads', flush=True)
            for suboffset in range(offset, offset + size, 0x10000):
                read_block(suboffset, 0x10000)
        else:
            raise RuntimeError(f'Read failed at {offset:#x}; retained partial blocks, no complete backup')

    try:
        for offset in range(0, 0x1000000, args.chunk_size):
            read_block(offset, args.chunk_size)
        output = args.directory / 'nano-original-16mb.bin'
        with output.open('xb') as stream:
            expected = 0
            for record in records:
                if record['offset'] != expected:
                    raise RuntimeError('Non-contiguous backup')
                data = (args.directory / record['file']).read_bytes()
                if hashlib.sha256(data).hexdigest() != record['sha256']:
                    raise RuntimeError('Local block checksum mismatch')
                stream.write(data)
                expected += len(data)
            if expected != 0x1000000:
                raise RuntimeError('Incomplete backup length')
        print(f'COMPLETE {output}; SHA256={hashlib.sha256(output.read_bytes()).hexdigest()}', flush=True)
    finally:
        (args.directory / 'manifest.json').write_text(json.dumps(records, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
