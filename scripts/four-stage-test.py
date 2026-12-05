"""Acceptance harness: local credential import; non-mutating remote SSH tests."""
import argparse
import base64
import importlib.util
import json
from pathlib import Path
import re
import time
import uuid

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'private'
spec=importlib.util.spec_from_file_location('board',ROOT/'scripts/ssh-board-test.py')
board=importlib.util.module_from_spec(spec);spec.loader.exec_module(board)
parser=argparse.ArgumentParser()
parser.add_argument('action',choices=['memory-create','memory-check','memory-update-delete','ssh','ssh-key','lan','wifi','persistence'])
args=parser.parse_args()

def command(conn,line,prefix=None,timeout=20):
    conn.reset_input_buffer();board.send_line(conn,line)
    data=bytearray();start=time.monotonic()
    while time.monotonic()-start<timeout:
        data.extend(conn.read(conn.in_waiting or 1))
        for s in data.decode('utf-8',errors='replace').splitlines():
            if prefix and s.startswith(prefix):
                raw=s[len(prefix):].strip()
                try:return json.loads(raw)
                except json.JSONDecodeError:pass
            if not prefix and s.startswith('{'):
                try:return json.loads(s)
                except json.JSONDecodeError:pass
    raise RuntimeError('No structured response (raw serial suppressed)')

def cap(conn,name,payload):
    return command(conn,'cap call '+name+' '+board.quoted(json.dumps(payload,separators=(',',':'))))

def cli(conn,line):return command(conn,line,'SSHCTL ')

def provision(conn,database):
    def send(line):
        reply=board.transact(conn,line,1)
        if 'SSHCTL_ADMIN ESP_OK' not in reply:raise RuntimeError('SSH admin operation rejected; no credential echo logged')
    send('sshctl_admin begin')
    raw=json.dumps(database,separators=(',',':')).encode()
    for start in range(0,len(raw),192):send('sshctl_admin chunk '+base64.b64encode(raw[start:start+192]).decode())
    send('sshctl_admin commit')

def fixture():return json.loads((PRIVATE/'memory-acceptance-fixture.json').read_text())

def find_fixture_id(obj,marker):
    if isinstance(obj,dict):
        if marker in str(obj.get('content','')):return obj.get('memory_id') or obj.get('id')
        for value in obj.values():
            found=find_fixture_id(value,marker)
            if found:return found
    if isinstance(obj,list):
        for value in obj:
            found=find_fixture_id(value,marker)
            if found:return found
    return None

report={'action':args.action}
with board.connect_serial('COM3') as conn:
    if args.action=='memory-create':
        f={'memory_id':'acceptance_'+uuid.uuid4().hex[:12],'marker':'nano-'+uuid.uuid4().hex[:10]}
        payload={**{'memory_id':f['memory_id']},'content':'TEST FIXTURE ONLY: ubuntu-main acceptance marker is '+f['marker'],
                 'tags':'acceptance-test,ubuntu-main','keywords':'acceptance marker ubuntu-main'}
        r=cap(conn,'memory_store',payload)
        if r.get('memory_id'):f['memory_id']=r['memory_id']
        assert r.get('ok'), 'memory_store failed'
        (PRIVATE/'memory-acceptance-fixture.json').write_text(json.dumps(f),encoding='utf-8')
        report['stored']=True
    elif args.action=='memory-check':
        f=fixture();r=cap(conn,'memory_list',{})
        report['persisted']=f['marker'] in json.dumps(r)
        assert report['persisted']
    elif args.action=='memory-update-delete':
        f=fixture();current=cap(conn,'memory_list',{})
        current_id=find_fixture_id(current,f['marker']);assert current_id
        r=cap(conn,'memory_update',{'memory_id':current_id,'content':'TEST FIXTURE ONLY: updated marker '+f['marker']+'-updated'})
        assert r.get('ok');report['updated']=True
        # Updating replaces the item; always use the returned new ID.
        f['memory_id']=r['memory_id']
        r=cap(conn,'memory_list',{});assert f['marker']+'-updated' in json.dumps(r)
        r=cap(conn,'memory_forget',{'memory_id':f['memory_id']});assert r.get('ok')
        r=cap(conn,'memory_list',{});assert f['marker'] not in json.dumps(r);report['deleted']=True
    elif args.action=='ssh':
        p=json.loads((PRIVATE/'ssh-test-target.json').read_text(encoding='utf-8-sig'))
        pin=json.loads((PRIVATE/'ssh-test-hostkey.json').read_text(encoding='utf-8-sig'))
        host={k:p[k] for k in ('host','port','username')}
        host.update(fingerprint=pin['fingerprint'],credential_ref='ubuntu-password',policy='approve',enabled=True)
        # Two logical host profiles share a credential; they are not two physical servers.
        db={'hosts':{'ubuntu-main':host,'ubuntu-inspect':{**host,'policy':'inspect'}},
            'credentials':{'ubuntu-password':{'type':'password','password':p['password']}}}
        provision(conn,db)
        r=cli(conn,'sshctl list');assert set(r)==set(db['hosts']) and p['password'] not in json.dumps(r);report['multi_profile_redacted']=True
        r=cli(conn,'sshctl inspect ubuntu-main hostname');assert r['exit_code']==0 and r['host_key_verified'];report['hostname']=r['stdout'].strip()
        r=cli(conn,'sshctl exec ubuntu-inspect "hostname"');assert r['error']=='inspect_only';report['policy_denied']=True
        r=cli(conn,'sshctl inspect unknown hostname');assert r['error']=='unknown_or_disabled_host';report['unknown_denied']=True
        r=cli(conn,'sshctl exec ubuntu-main "hostname"');assert r['error']=='approval_required';request=r['request_id']
        r=cap(conn,'ssh_cli',{'command_line':'sshctl_admin approve '+request});assert not r['ok'];report['agent_admin_denied']=True
        response=board.transact(conn,'sshctl_admin approve '+request,1);assert 'ESP_OK' in response
        r=cli(conn,'sshctl exec ubuntu-main "hostname"');assert r['exit_code']==0;report['approved_exec']=True
        r=cli(conn,'sshctl exec ubuntu-main "hostname"');assert r['error']=='approval_required';report['approval_single_use']=True
        response=board.transact(conn,'sshctl_admin credential-delete ubuntu-password',1)
        assert 'SSHCTL_ADMIN ESP_ERR_INVALID_ARG' in response;report['referenced_credential_delete_denied']=True
        response=board.transact(conn,'sshctl_admin enabled ubuntu-inspect false',1);assert 'SSHCTL_ADMIN ESP_OK' in response
        r=cli(conn,'sshctl inspect ubuntu-inspect hostname');assert r['error']=='unknown_or_disabled_host';report['disabled_host_denied']=True
        response=board.transact(conn,'sshctl_admin host-delete ubuntu-inspect',1);assert 'SSHCTL_ADMIN ESP_OK' in response
        r=cli(conn,'sshctl list');assert 'ubuntu-inspect' not in r;report['host_delete']=True
        provision(conn,db)
        # Leave real host restricted to approval, not a blanket arbitrary-exec grant.
        r=cli(conn,'sshctl audit');assert any(x['state']=='finished' for x in r);report['audit']=True
        (PRIVATE/'ssh-manager-database.json').write_text(json.dumps(db,indent=2),encoding='utf-8')
    elif args.action=='ssh-key':
        import hashlib
        import io
        import socket
        import threading
        import paramiko
        original=json.loads((PRIVATE/'ssh-manager-database.json').read_text())
        key=paramiko.RSAKey.generate(2048);hostkey=paramiko.ECDSAKey.generate()
        pem=io.StringIO();key.write_private_key(pem)
        ready=threading.Event();finish=threading.Event();failures=[]
        class Server(paramiko.ServerInterface):
            def get_allowed_auths(self,username):return 'publickey'
            def check_auth_publickey(self,username,pubkey):return paramiko.AUTH_SUCCESSFUL if username=='acceptance' and pubkey==key else paramiko.AUTH_FAILED
            def check_channel_request(self,kind,chanid):return paramiko.OPEN_SUCCEEDED if kind=='session' else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED
            def check_channel_exec_request(self,channel,command):ready.set();return True
        listener=socket.socket();listener.settimeout(90);listener.bind(('192.168.10.105',0));listener.listen(1)
        port=listener.getsockname()[1]
        def serve():
            transport=None
            try:
                client,_=listener.accept();transport=paramiko.Transport(client);transport.add_server_key(hostkey)
                transport.start_server(server=Server());channel=transport.accept(15)
                if channel and ready.wait(15):
                    # Test fixture only: never evaluate the requested shell command.
                    channel.sendall(b'key-auth-fixture\n');channel.send_exit_status(0);channel.shutdown_write()
                    finish.wait(2);channel.close()
            except Exception as exc:failures.append(type(exc).__name__)
            finally:
                if transport:transport.close()
                listener.close()
        worker=threading.Thread(target=serve,daemon=True);worker.start()
        db=json.loads(json.dumps(original))
        db['credentials']['key-fixture']={'type':'key','private_key':pem.getvalue()}
        db['hosts']['key-fixture']={'host':'192.168.10.105','port':port,'username':'acceptance','credential_ref':'key-fixture',
                                  'fingerprint':hashlib.sha256(hostkey.asbytes()).hexdigest(),'policy':'inspect','enabled':True}
        try:
            provision(conn,db);r=cli(conn,'sshctl inspect key-fixture hostname')
            report['result']=r
            (PRIVATE/'four-stage-key-detail.json').write_text(json.dumps({'result':r,'server_errors':failures},indent=2),encoding='utf-8')
            assert r.get('exit_code')==0 and r.get('stdout')=='key-auth-fixture\n', 'Key authentication fixture failed'
            report['rsa_pem_auth_verified']=True
        finally:
            finish.set();listener.close();worker.join(timeout=3);provision(conn,original)
            report['original_database_restored']=True
    elif args.action=='lan':
        pages=[];offset=0
        while True:
            r=command(conn,f'lan scan {offset} 32','LAN ',timeout=45)
            assert r.get('ok') and r['resource_errors']==0
            assert r.get('saved') and r.get('inventory_saved')
            pages.append(r)
            print(json.dumps({'page_offset':offset,'observed':len(r['hosts'])}),flush=True)
            if not r['has_more']:break
            offset=r['next_offset']
            if len(pages)>128:raise RuntimeError('Large subnet: stop acceptance run rather than scan indefinitely')
        hosts={h['ip']:h for p in pages for h in p['hosts']}
        (PRIVATE/'lan-acceptance-pages.json').write_text(json.dumps(pages,indent=2),encoding='utf-8')
        target=json.loads((PRIVATE/'ssh-test-target.json').read_text())['host']
        assert target in hosts and 22 in hosts[target]['open_ports']
        report.update(pages=len(pages),network=pages[0]['network'],netmask=pages[0]['netmask'],hosts=hosts)
        invalid=command(conn,'lan scan 0 999','LAN ');assert not invalid['ok'];report['bounds_checked']=True
        cached=command(conn,'lan last','LAN ');assert cached['offset']==pages[-1]['offset'];report['persisted_page']=True
        inventory=command(conn,'lan inventory 0 32','LAN ')
        assert any(h['ip']==target for h in inventory['hosts']);report['inventory_saved']=True
        (PRIVATE/'lan-acceptance-pages.json').write_text(json.dumps(pages,indent=2),encoding='utf-8')
    elif args.action=='persistence':
        r=cli(conn,'sshctl list')
        assert set(r)=={'ubuntu-main','ubuntu-inspect'} and r['ubuntu-main']['policy']=='approve'
        report['host_database_persisted']=True
        r=cli(conn,'sshctl inspect ubuntu-main hostname')
        assert r['host_key_verified'] and r['exit_code']==0
        report['credential_and_pin_persisted']=True
        r=command(conn,'lan inventory 0 32','LAN ')
        target=json.loads((PRIVATE/'ssh-test-target.json').read_text())['host']
        assert any(h['ip']==target and 22 in h['open_ports'] for h in r['hosts'])
        report['inventory_persisted']=True
        r=cap(conn,'memory_list',{})
        assert fixture()['marker'] not in json.dumps(r)
        report['memory_deletion_persisted']=True
        text=board.transact(conn,'wifi_history',2)
        assert 'active=1 ssid=<HOME_WIFI_SSID>' in text
        report['home_reconnected']=True
        import requests
        owner=json.loads((PRIVATE/'web-security-owner.json').read_text())
        with requests.Session() as session:
            session.trust_env=False
            response=session.get(owner['url'],timeout=15,
                                 auth=(owner['username'],owner['password']),verify=str(PRIVATE/'nano-web-cert.pem'))
        assert response.status_code==200
        report['web_status']=response.status_code
    elif args.action=='wifi':
        text=board.transact(conn,'wifi_history selftest',2)
        assert 'WIFI_SELFTEST PASS' in text;report['policy_selftest']=True
        text=board.transact(conn,'wifi --apply',4)
        report['deliberate_disconnect_ignored']='Ignoring deliberate configuration disconnect' in text
        assert report['deliberate_disconnect_ignored']
        text=board.transact(conn,'wifi_history forget acceptance-no-such-network',2)
        assert 'ESP_ERR_NOT_FOUND' in text;report['forget_missing_checked']=True
        text=board.transact(conn,'wifi_history forget <HOME_WIFI_SSID>',2)
        assert 'ESP_ERR_INVALID_STATE' in text;report['active_delete_denied']=True
(PRIVATE/('four-stage-'+args.action+'.json')).write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False),flush=True)
