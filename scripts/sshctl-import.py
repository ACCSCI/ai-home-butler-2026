"""Import owner-managed SSH JSON over USB. Never print credential payload/echo."""
import argparse
import base64
import importlib.util
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('board',ROOT/'scripts/ssh-board-test.py')
board=importlib.util.module_from_spec(spec);spec.loader.exec_module(board)
parser=argparse.ArgumentParser(description='Replace the Nano SSH manager database from a local private JSON file.')
parser.add_argument('file',type=Path)
parser.add_argument('--port',default='COM3')
args=parser.parse_args()
db=json.loads(args.file.read_text(encoding='utf-8-sig'))
if not isinstance(db.get('hosts'),dict) or not isinstance(db.get('credentials'),dict):raise SystemExit('Expected hosts and credentials objects')
raw=json.dumps(db,separators=(',',':')).encode('utf-8')
if len(raw)>=12288:raise SystemExit('Database exceeds 12287-byte board limit')
with board.connect_serial(args.port) as conn:
    def send(line):
        reply=board.transact(conn,line,1)
        if 'SSHCTL_ADMIN ESP_OK' not in reply:raise RuntimeError('Import rejected; raw serial output suppressed')
    send('sshctl_admin begin')
    for offset in range(0,len(raw),192):send('sshctl_admin chunk '+base64.b64encode(raw[offset:offset+192]).decode('ascii'))
    send('sshctl_admin commit')
print(json.dumps({'imported':True,'hosts':len(db['hosts']),'credentials':len(db['credentials'])}))
