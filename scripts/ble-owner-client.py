"""Local BLE acceptance client. Secrets stay in ignored private/; never printed.

pip install bleak cryptography pyserial esptool
--provision writes only the BLE key namespace via USB, then resets (no erase).
Default tests read-only status, Wi-Fi scan, SSH metadata and hostname inspection.
--exercise-mode temporarily toggles Full Auto then restores the original value.
--chat sends a read-only test request to the real configured board Agent.
"""
import argparse
import asyncio
import json
from pathlib import Path
import secrets
import struct
import time
import uuid

from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = Path(__file__).resolve().parents[1]
KEY_FILE = ROOT / 'private/ble-owner.json'
SERVICE = '4c415700-6e61-4e6f-9000-000000000001'
INFO, RX, TX = [SERVICE[:-1] + str(i) for i in (2, 3, 4)]


def provision(port):
    import serial
    import esptool
    if KEY_FILE.exists():
        config = json.loads(KEY_FILE.read_text(encoding='utf-8'))
    else:
        config = {'version': 1, 'service': SERVICE, 'owner_key_hex': secrets.token_hex(32)}
        with KEY_FILE.open('x', encoding='utf-8') as file:
            json.dump(config, file, indent=2)
    key = config['owner_key_hex']
    if len(bytes.fromhex(key)) != 32:
        raise RuntimeError('Invalid saved key')
    connection = serial.Serial(port=None, baudrate=115200, timeout=0.2)
    connection.dtr = connection.rts = False
    connection.port = port
    connection.open()
    try:
        connection.reset_input_buffer()
        connection.write(('ble_owner set ' + key + '\r\n').encode())
        response = bytearray()
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            response.extend(connection.read(connection.in_waiting or 1))
            if b'BLE_OWNER ESP_OK' in response:
                break
        else:
            raise RuntimeError('USB provisioning not confirmed; no reset performed, secret retained locally')
        response[:] = b'\0' * len(response)
    finally:
        connection.close()
    chip = esptool.detect_chip(port=port, baud=115200)
    chip.hard_reset()
    chip._port.close()
    print('BLE key provisioned; board reset; private key file retained (not printed).')


class Client:
    def __init__(self, device, key):
        from bleak import BleakClient
        self.client = BleakClient(device, timeout=20)
        self.key = key
        self.counter = 0

    async def __aenter__(self):
        await self.client.connect()
        info = await self.client.read_gatt_char(INFO)
        if len(info) != 17 or info[0] != 1:
            await self.client.disconnect()
            raise RuntimeError('Unexpected BLE protocol')
        self.salt = bytes(info[1:])
        self.keys = [AESGCM(HKDF(algorithm=hashes.SHA256(), length=32, salt=self.salt,
                                info=b'nano-ble-owner-v1/' + direction).derive(self.key))
                     for direction in (b'request', b'response')]
        return self

    async def __aexit__(self, *args):
        await self.client.disconnect()

    async def send_packet(self, packet):
        for offset in range(0, len(packet), 16):
            await self.client.write_gatt_char(RX, struct.pack('<HH', offset, len(packet)) + packet[offset:offset+16], response=True)

    async def request(self, body, corrupt=False):
        self.counter += 1
        count = struct.pack('<I', self.counter)
        nonce, aad = b'\0' * 8 + count, self.salt + count
        packet = count + self.keys[0].encrypt(nonce, json.dumps(body, ensure_ascii=False).encode(), aad)
        if corrupt:
            packet = packet[:-1] + bytes([packet[-1] ^ 1])
        self.last_packet = packet
        await self.send_packet(packet)
        buffer = bytearray()
        expected = None
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            frame = await self.client.read_gatt_char(TX)
            if len(frame) < 4 or len(frame) > 128:
                raise RuntimeError('Invalid frame size')
            offset, total = struct.unpack('<HH', frame[:4])
            if total == 0 and not buffer:
                await asyncio.sleep(0.15)
                continue
            if expected is None:
                expected = total
            if total != expected or not 20 <= total <= 24576 or offset != len(buffer) or len(frame) <= 4:
                raise RuntimeError('Invalid frame sequence')
            buffer.extend(frame[4:])
            if len(buffer) == total:
                if buffer[:4] != count:
                    raise RuntimeError('Unexpected response sequence')
                return json.loads(self.keys[1].decrypt(nonce, bytes(buffer[4:]), aad))
            if len(buffer) > total:
                raise RuntimeError('Frame overflow')
        raise TimeoutError('No response; operation outcome unknown; no automatic retry')


async def run(args):
    from bleak import BleakScanner
    key = bytes.fromhex(json.loads(KEY_FILE.read_text(encoding='utf-8'))['owner_key_hex'])
    device = await BleakScanner.find_device_by_filter(lambda d, a: SERVICE in a.service_uuids, timeout=15)
    if not device:
        raise RuntimeError('Nano-Claw BLE service not found')
    report = {'device': device.address}
    async with Client(device, key) as c:
        report['status'] = await c.request({'op': 'status'})
        assert report['status'].get('ok')
        print('PASS authenticated BLE status; Wi-Fi connected:', report['status']['wifi_connected'], flush=True)
        config = await c.request({'op': 'wifi-config'})
        assert config.get('ok') and config.get('wifi_ssid')
        assert config['wifi_password'] == '' and config['ap_password'] == ''
        assert isinstance(config.get('_secrets', {}).get('wifi_password'), bool)
        report['wifi_config_redacted'] = True
        print('PASS BLE Wi-Fi configuration metadata, passwords redacted', flush=True)
        scan = await c.request({'op': 'wifi-scan'})
        assert scan.get('ok')
        report['wifi_scan_count'] = len(scan['networks'])
        print('PASS BLE Wi-Fi scan, count:', report['wifi_scan_count'], flush=True)
        before = await c.request({'op': 'ssh'})
        assert before.get('ok') and before['hosts']
        report['hosts'] = len(before['hosts'])
        report['credentials'] = len(before['credentials'])
        print('PASS shared SSH metadata:', report['hosts'], 'hosts;', report['credentials'], 'credentials', flush=True)
        try:
            if args.exercise_mode:
                changed = await c.request({'op': 'ssh', 'body': {'op': 'mode', 'revision': before['revision'], 'full_auto': not before['full_auto']}})
                assert changed.get('ok') and changed['full_auto'] != before['full_auto']
                report['full_auto_toggle'] = True
                print('PASS Full Auto toggle over BLE', flush=True)
            if args.inspect:
                result = await c.request({'op': 'ssh', 'body': {'op': 'inspect', 'id': args.inspect, 'inspection': 'hostname'}})
                assert result.get('ok'), result.get('error')
                for _ in range(40):
                    await asyncio.sleep(1)
                    result = await c.request({'op': 'ssh'})
                    if result.get('ok') and result['job']['state'] != 'running':
                        break
                report['inspect'] = result['job']
                assert 'minishark' in json.dumps(result['job']), 'Hostname inspection did not return expected test host'
                print('PASS BLE -> Nano -> pinned SSH hostname: minishark', flush=True)
            if args.chat:
                result = await c.request({'op': 'chat-send', 'id': uuid.uuid4().hex,
                                          'text': '蓝牙链路验收：请调用 ssh_cli 查询 sshctl mode，仅报告当前 full auto 状态，不修改任何设置。'})
                assert result.get('ok')
                for _ in range(60):
                    await asyncio.sleep(2)
                    result = await c.request({'op': 'chat-poll'})
                    report['chat'] = result
                    if result.get('seq', 0) > 1 and ('false' in result.get('text', '').lower() or 'true' in result.get('text', '').lower() or '关闭' in result.get('text', '') or '开启' in result.get('text', '')):
                        break
                assert report['chat'].get('seq', 0) > 1, 'Agent final reply not observed'
                print('PASS Agent reply received over BLE (details in private report)', flush=True)
        finally:
            if args.exercise_mode:
                current = await c.request({'op': 'ssh'})
                if current['full_auto'] != before['full_auto']:
                    restored = await c.request({'op': 'ssh', 'body': {'op': 'mode', 'revision': current['revision'], 'full_auto': before['full_auto']}})
                    assert restored.get('ok') and restored['full_auto'] == before['full_auto']
                print('RESTORED original Full Auto mode', flush=True)
    # Bad key cannot read status or invoke owner methods.
    async with Client(device, secrets.token_bytes(32)) as wrong:
        try:
            await wrong.request({'op': 'status'})
        except Exception:
            await asyncio.sleep(0.5)
            assert not wrong.client.is_connected, 'Wrong-key connection was not closed'
            report['wrong_key_rejected'] = True
        else:
            raise AssertionError('Wrong key was accepted')
    print('PASS wrong owner key rejected', flush=True)
    async with Client(device, key) as c:
        await c.request({'op': 'status'})
        try:
            await c.request({'op': 'status'}, corrupt=True)
        except Exception:
            await asyncio.sleep(0.5)
            assert not c.client.is_connected
            report['tamper_rejected'] = True
        else:
            raise AssertionError('Corrupt tag was accepted')
    print('PASS tampered ciphertext rejected', flush=True)
    async with Client(device, key) as c:
        await c.request({'op': 'status'})
        await c.send_packet(c.last_packet)
        await asyncio.sleep(1)
        assert not c.client.is_connected, 'Replay was accepted'
        report['replay_rejected'] = True
    print('PASS replay rejected', flush=True)
    with args.report.open('x', encoding='utf-8') as file:
        json.dump(report, file, ensure_ascii=False, indent=2)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--provision', action='store_true')
    parser.add_argument('--port', default='COM3')
    parser.add_argument('--exercise-mode', action='store_true')
    parser.add_argument('--inspect')
    parser.add_argument('--chat', action='store_true')
    parser.add_argument('--report', type=Path, default=ROOT / 'private/ble-acceptance.json')
    options = parser.parse_args()
    if options.provision:
        provision(options.port)
    else:
        if options.report.exists():
            raise SystemExit('Refusing to overwrite existing report')
        asyncio.run(run(options))
