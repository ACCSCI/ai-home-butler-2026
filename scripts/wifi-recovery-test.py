"""Two-network board test; private credentials never printed or captured to disk."""
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('board', ROOT / 'scripts/ssh-board-test.py')
board = importlib.util.module_from_spec(spec)
spec.loader.exec_module(board)
private = ROOT / 'private'
home = json.loads((private / 'ssh-test-target.json').read_text(encoding='utf-8-sig'))
hotspot = json.loads((private / 'hotspot-test-state.json').read_text(encoding='utf-8-sig'))
events = []

def record(text):
    for secret in (home['wifi_password'], hotspot['password']):
        if secret:
            text = text.replace(secret, '[REDACTED]')
    # Never retain console command echoes, including provisioning commands.
    lines = [s for s in text.splitlines() if any(k in s for k in
             ('WIFI_HISTORY ', 'WIFI_KNOWN ', 'wifi_recovery:', 'STA disconnected:', 'cmd=status'))]
    events.extend(lines)

def set_wifi(conn, ssid, password):
    reply = board.transact(conn, 'wifi --set --ssid ' + board.quoted(ssid) +
                           ' --password ' + board.quoted(password) + ' --apply', 3)
    record(reply)
    if 'cmd=set ok=0' in reply:
        raise RuntimeError('Board rejected Wi-Fi configuration')

def wait_ssid(conn, ssid, timeout):
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        status = board.transact(conn, 'wifi --status', 2)
        record(status)
        history = board.transact(conn, 'wifi_history', 1)
        record(history)
        if 'sta_connected=1' in status and any('active=1 ssid=' + ssid == s.split(' ', 2)[-1] for s in history.splitlines() if s.startswith('WIFI_KNOWN ')):
            ip = re.search(r'sta_ip=([\d.]+)', status)
            return {'seconds': round(time.monotonic() - start, 2), 'ip': ip[1] if ip else None}
    raise RuntimeError('Timed out waiting for expected network: ' + ssid)

report = {}
with board.connect_serial('COM3') as conn:
    try:
        report['baseline'] = wait_ssid(conn, home['wifi_ssid'], 30)
        print(json.dumps({'baseline': report['baseline']}), flush=True)
        set_wifi(conn, hotspot['ssid'], hotspot['password'])
        report['hotspot'] = wait_ssid(conn, hotspot['ssid'], 60)
        print(json.dumps({'hotspot': report['hotspot']}), flush=True)
        result = subprocess.run(['C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe', '-NoProfile',
                    '-File', str(ROOT / 'scripts/test-hotspot.ps1'), 'restore'], capture_output=True, timeout=45)
        if result.returncode:
            raise RuntimeError('PC hotspot restore failed')
        report['automatic_fallback'] = wait_ssid(conn, home['wifi_ssid'], 150)
        print(json.dumps({'automatic_fallback': report['automatic_fallback']}), flush=True)
    finally:
        # Restore only the original Wi-Fi fields; API and SSH settings untouched.
        set_wifi(conn, home['wifi_ssid'], home['wifi_password'])
        report['restored_home'] = wait_ssid(conn, home['wifi_ssid'], 60)
        (private / 'wifi-recovery-test.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        (private / 'wifi-recovery-events.log').write_text('\n'.join(events), encoding='utf-8')
print(json.dumps(report), flush=True)
