"""Read-only post-flash regression; never prints credentials or modifies the board."""
import hashlib
import json
import time
from pathlib import Path
import requests

root = Path(__file__).resolve().parents[1]
owner = json.loads((root / 'private/web-security-owner.json').read_text())
base = owner['url'].rstrip('/')
session = requests.Session()
session.trust_env = False
session.verify = str(root / 'private/nano-web-cert.pem')
session.auth = (owner['username'], owner['password'])
for name in ['index.html', 'favicon.ico', 'manifest.webmanifest', 'icon.svg',
             'sw.js', 'marked.umd.min.js', 'purify.min.js']:
    expected = (root / 'web/ble-console/dist' / name).read_bytes()
    response = session.get(base + '/' + name, timeout=(5, 15))
    response.raise_for_status()
    assert response.content == expected, name
    if name == 'index.html':
        assert b'crossorigin="use-credentials"' in expected
    print('PASS asset', name, hashlib.sha256(expected).hexdigest()[:12], flush=True)

for iteration in range(3):
    for path in ['/api/status', '/api/capabilities', '/api/ssh', '/api/config?groups=wifi,time']:
        started = time.monotonic()
        response = session.get(base + path, timeout=(5, 15))
        response.raise_for_status()
        data = response.json()
        if path == '/api/status':
            assert data['wifi_connected']
        if path == '/api/ssh':
            assert len(data['hosts']) == 2 and len(data['credentials']) == 1
            assert not data['full_auto']
        if path.startswith('/api/config'):
            assert not data.get('wifi_password') and not data.get('ap_password')
        print('PASS read', iteration + 1, path, round(time.monotonic() - started, 2), flush=True)

anon = requests.Session()
anon.trust_env = False
anon.verify = session.verify
for path in ['/api/status', '/api/ssh', '/manifest.webmanifest']:
    assert anon.get(base + path, timeout=(5, 15)).status_code == 401
print('PASS original host/credential counts, Full Auto OFF, secret redaction, authentication retained')
