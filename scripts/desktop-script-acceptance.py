"""Desktop acceptance: isolated fixtures only, no provisioning or destructive reset.

Records actual tool results privately. Restores the initial Full Auto setting even
on failure. --remote-dir verifies an Agent-created directory on the pinned host.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import time
import uuid

import requests

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / 'private'
spec = importlib.util.spec_from_file_location('board', ROOT / 'scripts/ssh-board-test.py')
board = importlib.util.module_from_spec(spec)
spec.loader.exec_module(board)
parser = argparse.ArgumentParser()
parser.add_argument('--remote-dir')
args = parser.parse_args()
owner = json.loads((PRIVATE / 'web-security-owner.json').read_text())
base = owner['url'].rstrip('/')
s = requests.Session()
s.trust_env = False
s.verify = str(PRIVATE / 'nano-web-cert.pem')
s.auth = (owner['username'], owner['password'])
report = {}
out = PRIVATE / 'desktop-acceptance-20260930'
out.mkdir(exist_ok=True)

def get(path):
    response = s.get(base + path, timeout=(5, 20))
    response.raise_for_status()
    return response

def post(path, body):
    token = get('/api/security/session').json()['csrf_token']
    response = s.post(base + path, json=body, headers={'X-CSRF-Token': token}, timeout=(5, 20))
    response.raise_for_status()
    return response.json()

def mode(value):
    state = get('/api/ssh').json()
    if state['full_auto'] != value:
        post('/api/ssh', {'op': 'mode', 'revision': state['revision'], 'full_auto': value})

def structured(conn, line):
    conn.reset_input_buffer()
    board.send_line(conn, line)
    raw = bytearray()
    start = time.monotonic()
    while time.monotonic() - start < 30:
        raw.extend(conn.read(conn.in_waiting or 1))
        for entry in raw.decode(errors='replace').splitlines():
            if entry.startswith('SSHCTL ') or entry.startswith('{'):
                try:
                    return json.loads(entry[7:] if entry.startswith('SSHCTL ') else entry)
                except json.JSONDecodeError:
                    pass
    raise RuntimeError('Structured SSH response missing')

initial = get('/api/ssh').json()
assert not initial['pending']['valid'] and initial['job']['state'] != 'running'
try:
    content = get('/files/scripts/desktop_accept_0930.lua').text
    assert '17575' in content and 'DESKTOP_LUA_0930_OK' in content
    (out / 'agent-created.lua').write_text(content, encoding='utf-8')
    report['board_agent_file_readback_sha256'] = hashlib.sha256(content.encode()).hexdigest()
    mode(True)
    with board.connect_serial('COM3') as conn:
        result = board.transact(conn, 'cap call lua_run_script ' + board.quoted(json.dumps({
            'path': '/fatfs/scripts/desktop_accept_0930.lua', 'timeout_ms': 2000})), 4)
        assert 'DESKTOP_LUA_0930_OK 17575' in result
        report['board_lua_independent_execution'] = True
        (out / 'lua-rerun.log').write_text(result, encoding='utf-8')
        # A unique bad script must fail without making the next script fail.
        bad = '/fatfs/scripts/desktop_error_' + uuid.uuid4().hex[:8] + '.lua'
        response = board.transact(conn, 'cap call write_file ' + board.quoted(json.dumps({
            'path': bad, 'content': 'error("EXPECTED_DESKTOP_ERROR")'})), 2)
        failure = board.transact(conn, 'cap call lua_run_script ' + board.quoted(json.dumps({
            'path': bad, 'timeout_ms': 1000})), 3)
        assert 'EXPECTED_DESKTOP_ERROR' in failure
        recovery = board.transact(conn, 'cap call lua_run_script ' + board.quoted(json.dumps({
            'path': '/fatfs/scripts/desktop_accept_0930.lua', 'timeout_ms': 2000})), 3)
        assert 'DESKTOP_LUA_0930_OK 17575' in recovery
        board.transact(conn, 'cap call delete_file ' + board.quoted(json.dumps({'path': bad})), 2)
        assert s.get(base + '/files' + bad.removeprefix('/fatfs'), timeout=15).status_code == 404
        report['lua_error_isolated_and_fixture_removed'] = True
        cases = [
            ('pipeline', "printf 'alpha\\nbeta\\n' | grep beta", 0),
            ('raw_dollar_quotes_newlines', "v=$(printf 'two words');\nprintf '%s\\n' \"$v\"; printf '%s\\n' '`literal`'", 0),
            ('streams', "printf 'STDOUT'; printf 'STDERR' >&2; exit 7", 7),
            ('bounded_output', 'seq 1 5000', 0),
            ('deadline', 'sleep 20', 124),
            ('after_timeout', 'hostname', 0),
        ]
        for label, command, expected in cases:
            payload = {'command_line': 'sshctl exec ubuntu-main -- ' + command}
            result = structured(conn, 'cap call ssh_cli ' + board.quoted(json.dumps(payload)))
            assert result['ok'] and result['host_key_verified'] and result['exit_code'] == expected, label
            if label == 'pipeline': assert result['stdout'] == 'beta\n'
            if label == 'raw_dollar_quotes_newlines': assert result['stdout'] == 'two words\n`literal`\n'
            if label == 'streams': assert result['stdout'] == 'STDOUT' and result['stderr'] == 'STDERR'
            if label == 'bounded_output': assert result['truncated']
            if label == 'after_timeout': assert result['stdout'].strip() == 'minishark'
            report[label] = result
            print('PASS', label, flush=True)
finally:
    mode(initial['full_auto'])
    final = get('/api/ssh').json()
    assert final['hosts'] == initial['hosts'] and final['credentials'] == initial['credentials']
    report['profiles_and_mode_restored'] = True
    (out / 'scripts.json').write_text(json.dumps(report, indent=2), encoding='utf-8')

if args.remote_dir:
    import paramiko
    assert re.fullmatch(r'/tmp/nano-desktop-0930\.[A-Za-z0-9]+', args.remote_dir)
    profile = json.loads((PRIVATE / 'ssh-test-target.json').read_text())
    pin = json.loads((PRIVATE / 'ssh-test-hostkey.json').read_text())
    assert (profile['host'], profile['port']) == (pin['host'], pin['port'])
    transport = paramiko.Transport((profile['host'], profile['port']))
    try:
        transport.get_security_options().key_types = ('ecdsa-sha2-nistp256',)
        transport.start_client(timeout=10)
        key = transport.get_remote_server_key()
        assert hashlib.sha256(key.asbytes()).hexdigest() == pin['fingerprint']
        transport.auth_password(profile['username'], profile['password'])
        sftp = paramiko.SFTPClient.from_transport(transport)
        with sftp.open(args.remote_dir + '/check.sh', 'r') as handle: script = handle.read().decode()
        (out / 'agent-remote-check.sh').write_text(script, encoding='utf-8')
        assert 'DESKTOP_SHELL_0930_OK' in script and 'grep' in script
        channel = transport.open_session(timeout=10)
        channel.settimeout(15)
        channel.exec_command('timeout 10s sh ' + args.remote_dir + '/check.sh')
        stdout = channel.makefile('rb').read(4096).decode()
        stderr = channel.makefile_stderr('rb').read(4096).decode()
        assert channel.recv_exit_status() == 0 and not stderr
        assert 'DESKTOP_SHELL_0930_OK' in stdout and 'minishark' in stdout
        assert 'beta' in stdout.splitlines() and 'alpha' not in stdout.splitlines()
        report['remote_independent_execution'] = stdout
        channel.close()
        report['remote_file_independent_sftp_readback'] = args.remote_dir
        print('PASS remote file independent pinned SFTP readback')
    finally:
        transport.close()
    (out / 'scripts.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
print('PASS board file, Lua execution/error recovery; SSH shell/streams/output/deadline')
