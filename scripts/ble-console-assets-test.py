"""Read-only byte parity/security checks for the final board and local Worker."""
import hashlib
import json
from pathlib import Path
import requests

root=Path(__file__).resolve().parents[1]
private=root/'private'
owner=json.loads((private/'web-security-owner.json').read_text())
session=requests.Session();session.trust_env=False
session.auth=(owner['username'],owner['password']);session.verify=str(private/'nano-web-cert.pem')
base=owner['url'].rstrip('/')
names=['index.html','favicon.ico','manifest.webmanifest','icon.svg','sw.js','marked.umd.min.js','purify.min.js']
for name in names:
    expected=(root/'web/ble-console/dist'/name).read_bytes()
    response=session.get(base+'/'+name,timeout=20);response.raise_for_status()
    assert response.content==expected, 'Board asset mismatch: '+name
    assert 'nosniff' in response.headers.get('X-Content-Type-Options','')
    print('PASS board asset parity:',name,hashlib.sha256(expected).hexdigest()[:12])
response=session.get(base+'/ble/',timeout=20);response.raise_for_status()
assert response.content==(root/'web/ble-console/dist/index.html').read_bytes()
assert response.history and response.history[0].status_code==302
assert session.get(base+'/no-such-file',timeout=20).status_code==404
anon=requests.Session();anon.trust_env=False;anon.verify=session.verify
assert anon.get(base+'/ble/',timeout=20).status_code==401
state=session.get(base+'/api/ssh',timeout=20).json()
assert state['ok'] and not state['full_auto'] and len(state['hosts'])==2 and len(state['credentials'])==1
assert session.get(base+'/',timeout=20).status_code==200
print('PASS original Wi-Fi console; BLE asset auth; original hosts/credentials retained; Full Auto OFF')
local=requests.Session();local.trust_env=False
for name in names:
    r=local.get('http://127.0.0.1:8787/'+name,timeout=10);r.raise_for_status()
    assert r.content==(root/'web/ble-console/dist'/name).read_bytes(),'Worker asset mismatch: '+name
assert local.get('http://127.0.0.1:8787/',timeout=10).content==(root/'web/ble-console/dist/index.html').read_bytes()
assert local.get('http://127.0.0.1:8787/private/ble-owner.json',timeout=10).status_code==404
assert local.post('http://127.0.0.1:8787/',json={},timeout=10).status_code==405
print('PASS Worker/board/source byte parity; private path absent; no management POST proxy')
