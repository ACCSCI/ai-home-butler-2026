"""Phone hotspot test stages; no PC hotspot manipulation, no secret logging."""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import time

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / 'private'
spec = importlib.util.spec_from_file_location('board', ROOT / 'scripts/ssh-board-test.py')
board = importlib.util.module_from_spec(spec)
spec.loader.exec_module(board)
parser = argparse.ArgumentParser()
parser.add_argument('action', choices=['connect', 'status', 'fallback', 'restore'])
args = parser.parse_args()
phone = json.loads((PRIVATE / 'phone-hotspot.json').read_text(encoding='utf-8-sig'))
home = json.loads((PRIVATE / 'ssh-test-target.json').read_text(encoding='utf-8-sig'))
events = []

def capture(text):
    # Retain only expected diagnostics, never command echoes or passwords.
    for line in text.splitlines():
        if any(s in line for s in ('WIFI_HISTORY ', 'WIFI_KNOWN ', 'cmd=status', 'STA disconnected:', 'wifi_recovery:')):
            for secret in (phone['password'], home['wifi_password']):
                if secret:
                    line = line.replace(secret, '[REDACTED]')
            events.append(line)

with board.connect_serial('COM3') as conn:
    if args.action in ('connect', 'restore'):
        ssid, password = (phone['ssid'], phone['password']) if args.action == 'connect' else (home['wifi_ssid'], home['wifi_password'])
        reply = board.transact(conn, 'wifi --set --ssid ' + board.quoted(ssid) + ' --password ' + board.quoted(password) + ' --apply', 3)
        if 'cmd=set ok=1' not in reply:
            raise RuntimeError('Wi-Fi config not acknowledged; no raw reply logged')
        capture(reply)
    target = phone['ssid'] if args.action == 'connect' else home['wifi_ssid']
    started = time.monotonic()
    result = None
    while time.monotonic() - started < (150 if args.action == 'fallback' else 60):
        status = board.transact(conn, 'wifi --status', 2)
        history = board.transact(conn, 'wifi_history', 1)
        capture(status)
        capture(history)
        active = next((s.split('active=1 ssid=', 1)[1].strip() for s in history.splitlines() if 'WIFI_KNOWN ' in s and 'active=1 ssid=' in s), None)
        # Asynchronous connection events may arrive alongside an older status.
        # Derive connected/IP from the same CMD_WIFI record, never mixed logs.
        status_line = next((s for s in reversed(status.splitlines()) if 'CMD_WIFI: cmd=status ok=1 ' in s), '')
        connected = 'sta_connected=1 ' in status_line
        ip = re.search(r'sta_ip=([\d.]+)', status_line)
        connected = bool(connected and ip and ip[1] != '0.0.0.0')
        count = re.search(r'WIFI_HISTORY count=(\d+)', history)
        result = {'action': args.action, 'connected': connected, 'active_ssid': active,
                  'ip': ip[1] if ip else None, 'history_count': int(count[1]) if count else None,
                  'elapsed_seconds': round(time.monotonic() - started, 2)}
        if (args.action == 'status' and count and ip) or (connected and active == target):
            break
    result['passed'] = bool(count and ip) if args.action == 'status' else (connected and active == target)
    (PRIVATE / ('phone-wifi-' + args.action + '.json')).write_text(json.dumps(result, indent=2), encoding='utf-8')
    (PRIVATE / ('phone-wifi-' + args.action + '.log')).write_text('\n'.join(events), encoding='utf-8')
    print(json.dumps(result), flush=True)
    if not result['passed']:
        raise SystemExit(1)
