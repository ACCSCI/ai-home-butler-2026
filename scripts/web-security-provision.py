"""Generate per-device HTTPS identity and owner login; import over USB without logging secrets.
Existing computer credential files are never changed. No eFuse/partition writes.
"""
import argparse, base64, datetime, hashlib, importlib.util, ipaddress, json, secrets
from pathlib import Path
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'private'
parser=argparse.ArgumentParser()
parser.add_argument('action',choices=['prepare','import','leaf-certificate','certificate-ip'])
parser.add_argument('--port',default='COM3')
parser.add_argument('--ip',help='Observed board IPv4 for certificate-ip; preserves all existing SANs and keys')
args=parser.parse_args()
path=PRIVATE/'web-security-owner.json'
if args.action=='prepare':
    if path.exists():raise SystemExit('Owner identity already exists; refusing to overwrite')
    key=ec.generate_private_key(ec.SECP256R1())
    now=datetime.datetime.now(datetime.timezone.utc)
    name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'Nano ESP-Claw owner endpoint')])
    cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now-datetime.timedelta(days=1))
          .not_valid_after(now+datetime.timedelta(days=365))
          .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address('192.168.10.108')),
              x509.IPAddress(ipaddress.ip_address('192.168.4.1')),x509.DNSName('nano-claw.local')]),critical=False)
          .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
          .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]),critical=False)
          .sign(key,hashes.SHA256()))
    password=secrets.token_hex(24)
    header='Basic '+base64.b64encode(('admin:'+password).encode()).decode()
    config={'certificate':cert.public_bytes(serialization.Encoding.PEM).decode(),
            'private_key':key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()).decode(),
            'auth_hash':hashlib.sha256(header.encode()).hexdigest(),'ap_password':secrets.token_hex(16)}
    path.write_text(json.dumps({'username':'admin','password':password,'url':'https://192.168.10.108/',
                               'certificate_sha256':cert.fingerprint(hashes.SHA256()).hex(),'board_config':config},indent=2),encoding='utf-8')
    (PRIVATE/'nano-web-cert.pem').write_text(config['certificate'],encoding='ascii')
    print(json.dumps({'prepared':True,'owner_file':str(path),'certificate_sha256':cert.fingerprint(hashes.SHA256()).hex()}))
elif args.action in ('leaf-certificate','certificate-ip'):
    # Correct an earlier development certificate without changing any password/key.
    owner=json.loads(path.read_text())
    config=owner['board_config']
    previous=x509.load_pem_x509_certificate(config['certificate'].encode())
    names=list(previous.extensions.get_extension_for_class(x509.SubjectAlternativeName).value)
    if args.action=='certificate-ip':
        if not args.ip:raise SystemExit('--ip required')
        address=ipaddress.IPv4Address(args.ip)
        name=x509.IPAddress(address)
        if name not in names:names.append(name)
        backup=PRIVATE/'backups'/('owner-before-ip-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'.json')
        with backup.open('x',encoding='utf-8') as saved:saved.write(path.read_text())
        owner['url']='https://'+str(address)+'/'
    elif not previous.extensions.get_extension_for_class(x509.BasicConstraints).value.ca:
        raise SystemExit('Certificate is already an end-entity certificate; no change')
    key=serialization.load_pem_private_key(config['private_key'].encode(),password=None)
    cert=(x509.CertificateBuilder().subject_name(previous.subject).issuer_name(previous.issuer)
          .public_key(key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(previous.not_valid_before_utc).not_valid_after(previous.not_valid_after_utc)
          .add_extension(x509.SubjectAlternativeName(names),critical=False)
          .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
          .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]),critical=False)
          .sign(key,hashes.SHA256()))
    config['certificate']=cert.public_bytes(serialization.Encoding.PEM).decode()
    owner['certificate_sha256']=cert.fingerprint(hashes.SHA256()).hex()
    path.write_text(json.dumps(owner,indent=2),encoding='utf-8')
    (PRIVATE/'nano-web-cert.pem').write_text(config['certificate'],encoding='ascii')
    (PRIVATE/'nano-web-cert.cer').write_bytes(cert.public_bytes(serialization.Encoding.DER))
    print(json.dumps({'certificate_ca':False,'credentials_unchanged':True,'import_required':True}))
else:
    config=json.loads(path.read_text())['board_config']
    spec=importlib.util.spec_from_file_location('board',ROOT/'scripts/ssh-board-test.py')
    board=importlib.util.module_from_spec(spec);spec.loader.exec_module(board)
    raw=json.dumps(config,separators=(',',':')).encode()
    assert len(raw)<6144
    with board.connect_serial(args.port) as conn:
        def send(command):
            result=board.transact(conn,command,1)
            if 'WEB_ADMIN ESP_OK' not in result:raise RuntimeError('Owner import rejected; raw serial suppressed')
        send('web_admin begin')
        for start in range(0,len(raw),192):send('web_admin chunk '+base64.b64encode(raw[start:start+192]).decode())
        send('web_admin commit')
    print(json.dumps({'imported':True,'restart_required':True}))
