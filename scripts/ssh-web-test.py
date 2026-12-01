"""Nano owner UI/API acceptance. Uses only hostname remotely; preserves real profiles.

Requires deployed firmware and COM3. Temporary objects are removed and Full Auto
restored in finally. Never prints credentials or raw serial logs.
"""
import importlib.util
import json
import time
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / 'private'
spec = importlib.util.spec_from_file_location('board', ROOT / 'scripts/ssh-board-test.py')
board = importlib.util.module_from_spec(spec)
spec.loader.exec_module(board)
owner = json.loads((PRIVATE / 'web-security-owner.json').read_text())
base = owner['url'].rstrip('/')
session = requests.Session()
session.trust_env = False
session.verify = str(PRIVATE / 'nano-web-cert.pem')
session.auth = (owner['username'], owner['password'])
report = {}

def snapshot():
    for _ in range(35):
        r = session.get(base + '/api/ssh', timeout=20)
        if r.status_code == 409:
            time.sleep(1)
            continue
        assert r.status_code == 200, 'Snapshot unavailable'
        return r.json()
    raise RuntimeError('SSH stayed busy')

def post(body, expected=200):
    token = session.get(base + '/api/security/session', timeout=15).json()['csrf_token']
    r = session.post(base + '/api/ssh', json=body, headers={'X-CSRF-Token': token}, timeout=20)
    assert r.status_code == expected, f'Unexpected status for {body.get("op")}: {r.status_code}'
    return r.json()

def mutate(op, **kwargs):
    return post(dict(op=op, revision=snapshot()['revision'], **kwargs))

def cli(conn, line):
    conn.reset_input_buffer()
    board.send_line(conn, line)
    raw = bytearray()
    start = time.monotonic()
    while time.monotonic() - start < 25:
        raw.extend(conn.read(conn.in_waiting or 1))
        for entry in raw.decode('utf-8', errors='replace').splitlines():
            if entry.startswith('SSHCTL '):
                try:
                    return json.loads(entry[7:])
                except json.JSONDecodeError:
                    pass
    raise RuntimeError('Structured SSH response missing; raw log suppressed')

def wait_job(request_id):
    for _ in range(25):
        state = snapshot()
        if state['job']['request_id'] == request_id and state['job']['state'] == 'finished':
            return state['job']['result']
        time.sleep(1)
    raise RuntimeError('Owner job did not finish')

initial = snapshot()
fixture = 'web-acceptance-host'
credential = 'web-acceptance-cred'
assert fixture not in initial['hosts'] and credential not in initial['credentials'], 'Fixture ID already exists'
assert not initial['pending']['valid'] and initial['job']['state'] != 'running', 'User task in progress'
assert len(initial['hosts']) < 8 and len(initial['credentials']) < 8, 'No fixture capacity'
source = initial['hosts']['ubuntu-main']
try:
    anon = requests.Session(); anon.trust_env = False; anon.verify = session.verify
    for method in ['GET', 'POST']:
        assert anon.request(method, base + '/api/ssh', json={} if method == 'POST' else None, timeout=15).status_code == 401
    assert session.post(base + '/api/ssh', json={'op': 'mode', 'full_auto': True}, timeout=15).status_code == 403
    token = session.get(base + '/api/security/session', timeout=15).json()['csrf_token']
    assert session.post(base + '/api/ssh', json={'op': 'mode', 'full_auto': True},
                        headers={'X-CSRF-Token':token,'Origin':'https://untrusted.invalid'}, timeout=15).status_code == 403
    report['auth_csrf_origin'] = True
    mutate('mode', full_auto=False)
    stale = snapshot()['revision']
    mutate('credential-save', id=credential, value={'type':'password','password':'acceptance-not-a-real-password'})
    post({'op':'mode','revision':stale,'full_auto':True}, 400)
    mutate('credential-save', id=credential, value={'type':'password','password':''})
    state = snapshot()
    assert state['credentials'][credential]['configured']
    assert 'acceptance-not-a-real-password' not in json.dumps(state)
    assert set(state['credentials'][credential]) == {'type','configured','references','has_passphrase'}
    report['write_only_blank_preserved_stale_rejected'] = True
    host = {**source, 'policy':'inspect', 'enabled':True, 'label':'Temporary acceptance fixture'}
    post({'op':'host-save','revision':state['revision'],'id':fixture,'value':host}, 400)
    mutate('host-save', id=fixture, value={**host,'credential_ref':credential}, confirm_trust=True)
    post({'op':'credential-delete','revision':snapshot()['revision'],'id':credential,'confirm':True},400)
    mutate('host-save', id=fixture, value=host, confirm_trust=True)
    report['trust_and_referenced_credential_guards'] = True
    with board.connect_serial('COM3') as conn:
        assert cli(conn,f'sshctl exec {fixture} "hostname"')['error'] == 'inspect_only'
        mutate('mode', full_auto=True)
        assert cli(conn,'sshctl mode')['full_auto']
        r = cli(conn,f'sshctl exec {fixture} "hostname"')
        assert r['ok'] and r['host_key_verified'] and r['exit_code'] == 0
        report['full_auto_bypasses_inspect_without_approval'] = True
        mutate('host-save', id=fixture, value={**host,'enabled':False})
        assert cli(conn,f'sshctl exec {fixture} "hostname"')['error'] == 'unknown_or_disabled_host'
        mutate('host-save', id=fixture, value={**host,'fingerprint':'0'*64}, confirm_trust=True)
        r = cli(conn,f'sshctl exec {fixture} "hostname"')
        assert not r['ok'] and not r['host_key_verified'] and r['stage']=='host_key_verify'
        mutate('host-save', id=fixture, value=host, confirm_trust=True)
        report['full_auto_still_checks_enable_and_pin'] = True
        mutate('mode', full_auto=False)
        assert cli(conn,f'sshctl exec {fixture} "hostname"')['error']=='inspect_only'
        mutate('host-save',id=fixture,value={**host,'policy':'approve'})
        r=cli(conn,f'sshctl exec {fixture} "hostname"'); assert r['error']=='approval_required'
        request_id=r['request_id']
        assert cli(conn,f'sshctl exec {fixture} "uptime"')['error']=='another_approval_pending'
        post({'op':'approve','request_id':request_id})
        result=wait_job(request_id)
        assert result['ok'] and result['exit_code']==0
        before=len([a for a in snapshot()['audit'] if a['state']=='started' and a['host_id']==fixture])
        post({'op':'approve','request_id':request_id})
        after=len([a for a in snapshot()['audit'] if a['state']=='started' and a['host_id']==fixture])
        assert before==after
        assert cli(conn,'sshctl result '+request_id)['ok']
        report['web_approval_executes_once_and_agent_can_read_result']=True
        r=cli(conn,f'sshctl exec {fixture} "hostname"'); request_id=r['request_id']
        post({'op':'reject','request_id':request_id})
        post({'op':'approve','request_id':request_id},400)
        r=cli(conn,f'sshctl exec {fixture} "hostname"'); request_id=r['request_id']
        mutate('mode',full_auto=True)
        post({'op':'approve','request_id':request_id},400)
        report['reject_and_mode_change_invalidate_pending']=True
    r=post({'op':'probe','address':source['host'],'port':source['port']})
    result=wait_job(r['job']['request_id'])
    assert result['ok'] and result['host_key_sha256_hex'].lower()==source['fingerprint'].lower()
    assert not result['host_key_verified']
    report['probe_without_authentication']=True
    # Verify the global setting survives a real hardware reset, without erasing storage.
    mutate('mode',full_auto=True)
    before_reboot=snapshot()
    import esptool
    chip=esptool.detect_chip(port='COM3',baud=115200)
    chip.hard_reset();chip._port.close()
    restored=None
    for _ in range(45):
        try:
            response=session.get(base+'/api/ssh',timeout=3)
            if response.status_code==200:
                restored=response.json();break
        except requests.RequestException:
            pass
        time.sleep(1)
    assert restored and restored['full_auto'] and restored['job']['state']=='idle'
    assert restored['hosts']==before_reboot['hosts']
    report['full_auto_persists_reboot_without_job_replay']=True
finally:
    state=snapshot()
    if fixture in state['hosts']: mutate('host-delete',id=fixture,confirm=True)
    if credential in snapshot()['credentials']: mutate('credential-delete',id=credential,confirm=True)
    mutate('mode',full_auto=initial['full_auto'])
    final=snapshot()
    assert final['hosts']==initial['hosts'] and final['credentials']==initial['credentials']
    report['original_profiles_and_mode_restored']=True

(PRIVATE/'ssh-web-acceptance.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report))
