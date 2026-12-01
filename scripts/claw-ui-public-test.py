"""Read-only checks for the published original Claw UI; never loads private data."""
import base64
import hashlib
from pathlib import Path
import re
import sys
import requests

root = Path(__file__).resolve().parents[1]
base = 'https://nano-claw-console.nonesimple.workers.dev'
assets = root / 'web/ble-console/dist'
session = requests.Session()
# Public static assets only; opt in to the PC's configured proxy when direct
# Workers access is unavailable. Board/private tests must continue to bypass it.
session.trust_env = '--system-proxy' in sys.argv
names = ['index.html', 'favicon.ico', 'manifest.webmanifest', 'icon.svg', 'sw.js', 'marked.umd.min.js', 'purify.min.js']
for name in names:
    response = session.get(base + '/' + name, timeout=30)
    response.raise_for_status()
    assert response.content == (assets / name).read_bytes(), name
    assert response.headers.get('X-Content-Type-Options') == 'nosniff'
    print('PASS public asset parity:', name)
response = session.get(base + '/', timeout=30)
assert response.content == (assets / 'index.html').read_bytes()
assert response.content == (root / 'firmware/esp-claw/application/edge_agent/components/http_server/frontend_source/dist/index.html').read_bytes()
csp = response.headers['Content-Security-Policy']
for source in re.findall(r'<script\b[^>]*>([\s\S]*?)</script>', response.content.decode('utf-8')):
    digest = base64.b64encode(hashlib.sha256(source.encode()).digest()).decode()
    assert "'sha256-" + digest + "'" in csp
assert "script-src 'self' 'sha256-" in csp and "connect-src 'self'" in csp
assert session.get(base + '/private/ble-owner.json', timeout=20).status_code == 404
assert session.get(base + '/api/status', timeout=20).status_code == 404
assert session.post(base + '/', json={}, timeout=20).status_code == 405
print('PASS original UI bytes; CSP script hashes; no private files or management proxy')
