"""Board HTTPS/auth/CSRF/secret semantics acceptance. Prints only non-secret assertions."""
import base64, json, secrets, socket, ssl
from pathlib import Path
from urllib.parse import urlsplit
import requests

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'private'
owner=json.loads((PRIVATE/'web-security-owner.json').read_text())
BASE=owner['url'].rstrip('/')
HOST=urlsplit(BASE).hostname
cert=str(PRIVATE/'nano-web-cert.pem')
session=requests.Session();session.trust_env=False;session.verify=cert
session.auth=(owner['username'],owner['password'])
anon=requests.Session();anon.trust_env=False;anon.verify=cert
report={}
routes=[('GET','/'),('GET','/api/config'),('GET','/api/status'),('GET','/api/files'),
        ('GET','/files/no-such-file'),('GET','/api/capabilities'),('GET','/api/lua-modules'),
        ('GET','/api/webim/status'),('GET','/api/wechat/login/status'),('GET','/lua/no-such-app'),
        ('POST','/api/config'),('POST','/api/webim/send'),('POST','/api/restart'),
        ('POST','/api/files/mkdir'),('DELETE','/api/files'),('POST','/api/lua/no-such-app')]
for method,path in routes:
    r=anon.request(method,BASE+path,json={} if method!='GET' else None,timeout=15)
    assert r.status_code==401,(method,path,r.status_code)
report['unauthenticated_routes_denied']=len(routes)
with socket.socket() as s:
    s.settimeout(3);report['http_port_closed']=s.connect_ex((HOST,80))!=0
assert report['http_port_closed']
r=session.get(BASE+'/',timeout=15);assert r.status_code==200
report['https_certificate_verified']=True
r=session.get(BASE+'/api/config',timeout=15);assert r.status_code==200
config=r.json();secrets_status=config['_secrets']
assert secrets_status['llm_api_key'] and secrets_status['wifi_password'] and secrets_status['ap_password']
assert all(config[k]=='' for k in secrets_status)
report['secrets_redacted']=True
assert config['llm_max_tokens'] and config['llm_max_tokens_field']
report['nonsecret_token_fields_preserved']=True
for path in ['/api/config','/api/restart','/api/webim/send','/api/files/mkdir']:
    r=session.post(BASE+path,json={},timeout=15);assert r.status_code==403,(path,r.status_code)
report['csrf_missing_denied']=True
r=session.get(BASE+'/api/security/session',timeout=15);r.raise_for_status()
csrf=r.json()['csrf_token'];headers={'X-CSRF-Token':csrf}
r=session.post(BASE+'/api/config',json={'time_timezone':config['time_timezone']},headers={**headers,'Origin':'https://untrusted.invalid'},timeout=15)
assert r.status_code==403;report['cross_origin_denied']=True
fixture_key=next((k for k in ['search_brave_key','search_tavily_key','qq_app_secret'] if not secrets_status[k]),None)
assert fixture_key,'No unused field for non-destructive clear acceptance'
try:
    r=session.post(BASE+'/api/config',json={fixture_key:'acceptance-'+secrets.token_hex(12)},headers=headers,timeout=15);r.raise_for_status()
    r=session.get(BASE+'/api/config',timeout=15);assert r.json()['_secrets'][fixture_key] and r.json()[fixture_key]==''
    r=session.post(BASE+'/api/config',json={fixture_key:'','llm_api_key':'','wifi_password':'','time_timezone':config['time_timezone']},headers=headers,timeout=15);r.raise_for_status()
    status=session.get(BASE+'/api/config',timeout=15).json()['_secrets']
    assert all(status[k] for k in [fixture_key,'llm_api_key','wifi_password'])
    report['blank_preserves_secret']=True
    r=session.post(BASE+'/api/config',json={fixture_key:None},headers=headers,timeout=15);assert r.status_code==400
    r=session.post(BASE+'/api/config',json={'ap_password':None,'_confirm_secret_clear':True},headers=headers,timeout=15);assert r.status_code==400
    report['unconfirmed_clear_and_open_ap_denied']=True
finally:
    r=session.post(BASE+'/api/config',json={fixture_key:None,'_confirm_secret_clear':True},headers=headers,timeout=15);r.raise_for_status()
assert not session.get(BASE+'/api/config',timeout=15).json()['_secrets'][fixture_key]
report['explicit_clear_verified_fixture_removed']=True
def ws_status(auth,origin):
    context=ssl.create_default_context(cafile=cert)
    with socket.create_connection((HOST,443),timeout=10) as raw:
        with context.wrap_socket(raw,server_hostname=HOST) as s:
            parts=['GET /ws/webim HTTP/1.1','Host: '+HOST,'Upgrade: websocket','Connection: Upgrade',
                   'Sec-WebSocket-Key: '+base64.b64encode(secrets.token_bytes(16)).decode(),'Sec-WebSocket-Version: 13','Origin: '+origin]
            if auth:parts.append('Authorization: Basic '+base64.b64encode((owner['username']+':'+owner['password']).encode()).decode())
            s.sendall(('\r\n'.join(parts)+'\r\n\r\n').encode())
            data=s.recv(2048)
            return int(data.split(b'\r\n',1)[0].split()[1])
assert ws_status(False,BASE)==401
assert ws_status(True,'https://untrusted.invalid')==403
assert ws_status(True,BASE)==101
report['websocket_pre_handshake_auth_and_origin']=True
status=session.get(BASE+'/api/status',timeout=15).json()
assert not status['ap_active'];report['ap_closed_on_sta']=True
(PRIVATE/'web-security-test.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report))
