"""Verify a real cloud Agent uses Full Auto SSH, restoring the previous global mode."""
import json
import re
import subprocess
import sys
from pathlib import Path
import requests

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'private'
owner=json.loads((PRIVATE/'web-security-owner.json').read_text())
base=owner['url'].rstrip('/')
s=requests.Session();s.trust_env=False;s.verify=str(PRIVATE/'nano-web-cert.pem')
s.auth=(owner['username'],owner['password'])
def state():
    r=s.get(base+'/api/ssh',timeout=20);r.raise_for_status();return r.json()
def mode(value):
    current=state()
    token=s.get(base+'/api/security/session',timeout=15).json()['csrf_token']
    r=s.post(base+'/api/ssh',json={'op':'mode','revision':current['revision'],'full_auto':value},
             headers={'X-CSRF-Token':token},timeout=20);r.raise_for_status()
initial=state()
assert not initial['pending']['valid'] and initial['job']['state']!='running'
try:
    mode(True)
    completed=subprocess.run([sys.executable,str(ROOT/'scripts/minimax-board-test.py'),'ask',
        '--prompt-file',str(ROOT/'tmp/ssh-web-full-auto-prompt.txt'),'--label','web-full-auto-final'],
        capture_output=True,text=True,encoding='utf-8',timeout=155)
    assert completed.returncode==0,'Agent harness failed; raw output suppressed'
    result=json.loads((PRIVATE/'minimax-web-full-auto-final-result.json').read_text(encoding='utf-8'))
    trace=(PRIVATE/'minimax-web-full-auto-final-serial.log').read_text(encoding='utf-8')
    calls=[line for line in trace.splitlines() if 'tool_call' in line]
    report={'mode_tool_called':any('sshctl mode' in line for line in calls),
            'exec_tool_called':any('sshctl exec ubuntu-inspect' in line for line in calls),
            'full_auto_reported':bool(re.search(r'full_auto.{0,8}true',trace)),
            'hostname_reported':'minishark' in (result.get('final') or ''),
            'no_timeout_or_panic':not result['receive_timeout'] and not result['panic'] and not result['error'],
            'elapsed_seconds':result['elapsed_seconds']}
    assert all(value for key,value in report.items() if key!='elapsed_seconds'), 'Agent acceptance assertions failed; see private report'
finally:
    mode(initial['full_auto'])
    assert state()['hosts']==initial['hosts']
    print('Original mode and hosts restored')
(PRIVATE/'ssh-web-agent-acceptance.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report))
