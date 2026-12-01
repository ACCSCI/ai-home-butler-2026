"""Local test harness. Credentials stay in ignored private/; never print serial echoes.

Provisioning uses trust-on-first-use (TOFU) over the local network, not independent
identity verification. Pin changes fail closed. No server configuration changes.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import socket
import re
import time
import sys
import threading

sys.stdout.reconfigure(encoding='utf-8')

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / 'private'


def connect_serial(port):
    import serial
    conn = serial.Serial(port=None, baudrate=115200, timeout=0.2)
    conn.dtr = False
    conn.rts = False
    conn.port = port
    conn.open()
    return conn


def send_line(conn, command):
    # The USB console can drop a >256-byte burst before its reader drains RX.
    # Pace small packets; host write completion is not device consumption.
    payload = (command + '\r\n').encode('utf-8')
    for offset in range(0, len(payload), 48):
        conn.write(payload[offset:offset + 48])
        time.sleep(0.02)


def transact(conn, command, seconds):
    conn.reset_input_buffer()
    send_line(conn, command)
    data = bytearray()
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        data.extend(conn.read(conn.in_waiting or 1))
        if command.startswith(('ssh_probe ', 'ssh_test ', 'ssh_config ')):
            if re.search(rb'SSH_(?:PROBE|RESULT) \{[^\r\n]*\}\r?\n|SSH_PROFILE (?:SAVED|FAILED)\r?\n', data):
                break
        if command.startswith('cap call ') and re.search(rb'(?:^|\n)\{[^\r\n]*\}\r?\n', data):
            break
    return data.decode('utf-8', errors='replace')


def quoted(value):
    if any(c in value for c in '\r\n\x00'):
        raise ValueError('Invalid console value')
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'


def pc_check(profile):
    import paramiko
    pin_path = PRIVATE / 'ssh-test-hostkey.json'
    sock = socket.create_connection((profile['host'], profile['port']), timeout=8)
    transport = paramiko.Transport(sock)
    try:
        transport.get_security_options().key_types = ('ecdsa-sha2-nistp256',)
        transport.start_client(timeout=10)
        key = transport.get_remote_server_key()
        fingerprint = hashlib.sha256(key.asbytes()).hexdigest()
        pin = {'host': profile['host'], 'port': profile['port'],
               'type': key.get_name(), 'fingerprint': fingerprint,
               'trust': 'local-network TOFU, not independently verified'}
        if pin_path.exists():
            previous = json.loads(pin_path.read_text(encoding='utf-8'))
            if any(previous[k] != pin[k] for k in ('host', 'port', 'type', 'fingerprint')):
                raise RuntimeError('Host key changed; refusing authentication')
        else:
            with pin_path.open('x', encoding='utf-8') as f:
                json.dump(pin, f, indent=2)
        transport.auth_password(profile['username'], profile['password'])
        if not transport.is_authenticated():
            raise RuntimeError('Authentication failed')
        channel = transport.open_session(timeout=10)
        channel.settimeout(10)
        channel.exec_command('uname -s')
        response = channel.recv(1024).decode('utf-8', errors='replace').strip()
        code = channel.recv_exit_status()
        print(json.dumps({'pc_ssh_authenticated': True, 'os': response, 'exit_code': code,
                          'key_type': key.get_name(), 'trust': pin['trust']}))
        channel.close()
    finally:
        transport.close()


def encoded_profile(profile, fingerprint):
    payload = {k: profile[k] for k in ('host', 'port', 'username', 'password')}
    payload['fingerprint'] = fingerprint
    payload['allow_exec'] = profile.get('allow_exec') is True
    return base64.b64encode(json.dumps(payload, separators=(',', ':')).encode()).decode()


def parse_result(response, prefix='SSH_RESULT '):
    for line in response.splitlines():
        if prefix in line:
            return json.loads(line.split(prefix, 1)[1])
    raise RuntimeError('Board did not return a structured result')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['pc-check', 'wifi', 'scan', 'provision', 'probe', 'inspect', 'exec-check', 'exec-tests', 'guards', 'timeout', 'repeat', 'status'])
    parser.add_argument('--port', default='COM3')
    parser.add_argument('--operation', default='system', choices=['system', 'uptime', 'disk', 'hostname'])
    args = parser.parse_args()
    profile = json.loads((PRIVATE / 'ssh-test-target.json').read_text(encoding='utf-8'))
    if args.action == 'pc-check':
        pc_check(profile)
        return
    with connect_serial(args.port) as conn:
        if args.action == 'wifi':
            command = ('wifi --set --ssid ' + quoted(profile['wifi_ssid']) +
                       ' --password ' + quoted(profile['wifi_password']) + ' --apply')
            response = transact(conn, command, 25)
            # Never output the echoed command or full log.
            print(json.dumps({'wifi_config_saved': 'cmd=set ok=1' in response,
                              'station_got_ip': 'got ip' in response.lower() or 'sta ip:' in response.lower(),
                              'disconnect_reasons': re.findall(r'reason[=: ]+(\d+)', response)}))
        elif args.action == 'scan':
            response = transact(conn, 'wifi --scan', 12)
            for line in response.splitlines():
                if 'cmd=scan' in line or profile['wifi_ssid'].lower() in line.lower() or 'cmcc' in line.lower():
                    print(line)
        elif args.action == 'provision':
            pin = json.loads((PRIVATE / 'ssh-test-hostkey.json').read_text(encoding='utf-8'))
            if (pin['host'], pin['port']) != (profile['host'], profile['port']):
                raise RuntimeError('Profile does not match pinned target')
            encoded = encoded_profile(profile, pin['fingerprint'])
            response = transact(conn, 'ssh_config ' + encoded, 4)
            print(json.dumps({'profile_saved': 'SSH_PROFILE SAVED' in response}))
        elif args.action == 'exec-tests':
            cases = [('streams', "printf 'STDOUT'; printf 'STDERR' >&2; exit 7", 7),
                     ('truncate', 'seq 1 5000', 0), ('deadline', 'sleep 20', 124)]
            reports = []
            for name, command, exit_code in cases:
                start = time.monotonic()
                response = transact(conn, 'cap call ssh_exec ' + quoted(json.dumps({'command': command})), 18)
                result = next((json.loads(line) for line in response.splitlines() if line.startswith('{')), None)
                assert result and result['ok'] and result['complete'] and result['exit_code'] == exit_code
                if name == 'streams':
                    assert result['stdout'] == 'STDOUT' and result['stderr'] == 'STDERR'
                if name == 'truncate':
                    assert result['truncated']
                report = {'case': name, 'passed': True, 'exit_code': result['exit_code'],
                          'truncated': result['truncated'], 'elapsed_seconds': round(time.monotonic()-start, 2)}
                reports.append(report)
                print(json.dumps(report), flush=True)
            (PRIVATE / 'board-ssh-exec-tests.json').write_text(json.dumps(reports, indent=2), encoding='utf-8')
        elif args.action == 'exec-check':
            response = transact(conn, 'cap call ssh_exec ' + quoted('{"command":"hostname"}'), 5)
            for line in response.splitlines():
                if line.startswith('{'):
                    print(json.dumps(json.loads(line), ensure_ascii=False))
                    return
            raise RuntimeError('SSH exec result missing')
        elif args.action == 'repeat':
            def memory():
                cmd = 'cap call get_system_info ' + quoted('{"sections":["memory"]}')
                response = transact(conn, cmd, 2)
                for line in response.splitlines():
                    if line.startswith('{'):
                        return json.loads(line)['memory']
                raise RuntimeError('Memory response missing')
            before = memory()
            times = []
            for _ in range(10):
                start = time.monotonic()
                result = parse_result(transact(conn, 'ssh_test hostname', 22))
                assert result['ok'] and result['complete'] and result['exit_code'] == 0
                times.append(round(time.monotonic() - start, 3))
            after = memory()
            report = {'successes': len(times), 'seconds': times,
                      'heap_free_before': before['heap_free'], 'heap_free_after': after['heap_free'],
                      'internal_free_before': before['internal_free'], 'internal_free_after': after['internal_free']}
            (PRIVATE / 'board-ssh-repeat.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
            print(json.dumps(report))
        elif args.action == 'timeout':
            # Controlled silent TCP peer on this PC; never modifies Ubuntu.
            pin = json.loads((PRIVATE / 'ssh-test-hostkey.json').read_text(encoding='utf-8'))
            correct = encoded_profile(profile, pin['fingerprint'])
            route = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            route.connect((profile['host'], profile['port']))
            local_ip = route.getsockname()[0]
            route.close()
            listener = socket.socket()
            listener.bind((local_ip, 0))
            listener.listen(1)
            listener.settimeout(1)
            stop = threading.Event()
            accepted = threading.Event()
            def silent_peer():
                while not stop.is_set():
                    try:
                        peer, _ = listener.accept()
                    except socket.timeout:
                        continue
                    except OSError:
                        return
                    with peer:
                        accepted.set()
                        stop.wait(22)
                    return
            thread = threading.Thread(target=silent_peer, daemon=True)
            thread.start()
            fixture = {'host': local_ip, 'port': listener.getsockname()[1],
                       'username': 'unused', 'password': 'unused'}
            try:
                payload = encoded_profile(fixture, '0' * 64)
                assert 'SSH_PROFILE SAVED' in transact(conn, 'ssh_config ' + payload, 4)
                started = time.monotonic()
                result = parse_result(transact(conn, 'ssh_test hostname', 22))
                elapsed = time.monotonic() - started
                assert not result['ok'] and result['error'] == 'ESP_ERR_TIMEOUT'
                assert 14 <= elapsed < 20
                print(json.dumps({'timeout_bounded': True, 'elapsed_seconds': round(elapsed, 2),
                                  'stage': result['stage'], 'silent_peer_accepted': accepted.is_set()}))
            finally:
                stop.set()
                listener.close()
                thread.join(timeout=2)
                if 'SSH_PROFILE SAVED' not in transact(conn, 'ssh_config ' + correct, 4):
                    raise RuntimeError('CRITICAL: target restoration not confirmed')
        elif args.action == 'guards':
            pin = json.loads((PRIVATE / 'ssh-test-hostkey.json').read_text(encoding='utf-8'))
            correct = encoded_profile(profile, pin['fingerprint'])
            wrong = encoded_profile(profile, '0' * 64)
            try:
                if 'SSH_PROFILE SAVED' not in transact(conn, 'ssh_config ' + wrong, 4):
                    raise RuntimeError('Could not install negative-test pin')
                result = parse_result(transact(conn, 'ssh_test hostname', 22))
                assert not result['ok'] and result['stage'] == 'host_key_verify'
                assert not result['host_key_verified'] and not result['stdout']
                print(json.dumps({'wrong_key_rejected_before_auth': True}))
            finally:
                if 'SSH_PROFILE SAVED' not in transact(conn, 'ssh_config ' + correct, 4):
                    raise RuntimeError('CRITICAL: correct pin restoration not confirmed')
            response = transact(conn, 'cap call ssh_inspect ' + quoted('{"operation":"reboot"}'), 3)
            assert 'operation must be system, uptime, disk or hostname' in response
            print(json.dumps({'unsupported_operation_rejected': True, 'correct_profile_restored': True}))
        elif args.action in ('probe', 'inspect'):
            cmd = 'ssh_probe ' + profile['host'] if args.action == 'probe' else 'ssh_test ' + args.operation
            response = transact(conn, cmd, 22)
            prefix = 'SSH_PROBE ' if args.action == 'probe' else 'SSH_RESULT '
            for line in response.splitlines():
                if prefix in line:
                    result = json.loads(line.split(prefix, 1)[1])
                    result_path = PRIVATE / ('board-ssh-' + args.action + '-' + args.operation + '.json')
                    result_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
                    # Output read-only results; credentials and console echo excluded.
                    print(json.dumps(result, ensure_ascii=False))
                    return
            print(json.dumps({'result_received': False, 'panic': 'Guru Meditation' in response,
                              'unknown_command': 'Unrecognized command' in response}))
        else:
            response = transact(conn, 'wifi --status', 3)
            for line in response.splitlines():
                if 'cmd=status' in line:
                    print(line)


if __name__ == '__main__':
    main()
