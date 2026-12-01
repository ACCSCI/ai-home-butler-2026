"""Configure and exercise the on-device agent without echoing API credentials."""
import argparse
import json
from pathlib import Path
import re
import time
import requests
import importlib.util

spec = importlib.util.spec_from_file_location('ssh_board_test', Path(__file__).with_name('ssh-board-test.py'))
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
connect_serial, quoted, transact = helper.connect_serial, helper.quoted, helper.transact
send_line = helper.send_line

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / 'private'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['preflight', 'configure', 'configure-http', 'ask'])
    parser.add_argument('--port', default='COM3')
    parser.add_argument('--prompt-file', type=Path)
    parser.add_argument('--label', default='agent')
    args = parser.parse_args()
    cfg = json.loads((PRIVATE / 'minimax-config.json').read_text(encoding='utf-8'))
    if args.action == 'preflight':
        response = requests.post(cfg['base_url'] + '/v1/messages', timeout=30,
            headers={'x-api-key': cfg['api_key'], 'anthropic-version': '2023-06-01'},
            json={'model': cfg['model'], 'max_tokens': 64,
                  'messages': [{'role': 'user', 'content': 'Reply OK only.'}]})
        body = response.json()
        print(json.dumps({'status': response.status_code, 'model': body.get('model'),
                          'text': [b.get('text') for b in body.get('content', []) if b.get('type') == 'text'],
                          'error': body.get('error')}, ensure_ascii=False))
        return
    if args.action == 'configure-http':
        with connect_serial(args.port) as conn:
            status = transact(conn, 'wifi --status', 3)
        match = re.search(r'sta_connected=1 .*?sta_ip=([0-9.]+)', status)
        if not match:
            raise RuntimeError('No connected board IP detected')
        # Same board-local API used by its settings page; do not follow redirects.
        session = requests.Session()
        session.trust_env = False
        owner=json.loads((PRIVATE/'web-security-owner.json').read_text())
        session.auth=(owner['username'],owner['password'])
        session.verify=str(PRIVATE/'nano-web-cert.pem')
        endpoint='https://'+match[1]
        bootstrap=session.get(endpoint+'/api/security/session',timeout=15)
        bootstrap.raise_for_status()
        response = session.post(endpoint + '/api/config', timeout=15, allow_redirects=False,
            headers={'X-CSRF-Token':bootstrap.json()['csrf_token']},
            json={'llm_api_key': cfg['api_key'], 'llm_backend_type': cfg['backend'],
                  'llm_model': cfg['model'], 'llm_base_url': cfg['board_base_url'],
                  'llm_auth_type': 'none', 'llm_timeout_ms': '60000', 'llm_max_tokens': '2048',
                  'llm_max_tokens_field': 'max_tokens', 'llm_supports_tools': 'true',
                  'llm_supports_vision': 'false'})
        print(json.dumps({'board_config_status': response.status_code, 'result': response.json()}))
        return
    with connect_serial(args.port) as conn:
        if args.action == 'configure':
            command = ('setup custom backend=' + cfg['backend'] + ' url=' + cfg['board_base_url'] +
                       ' model=' + cfg['model'] + ' token=' + cfg['api_key'])
            # The console's unquoted mode preserves JSON quote characters.
            wire = 'cap call llm_config_command ' + json.dumps({'command': command}, separators=(',', ':')).replace(' ', '\\ ')
            if len(wire.encode()) >= 510:
                raise RuntimeError('Configuration exceeds console line limit')
            reply = transact(conn, wire, 5)
            # Neither raw command nor raw response are logged; use status only.
            status = transact(conn, 'cap call llm_config_command {"command":"status"}', 3)
            safe = status.replace(cfg['api_key'], '[REDACTED]')
            (PRIVATE / 'minimax-board-status.txt').write_text(safe, encoding='utf-8')
            print(json.dumps({'configured_model_in_status': cfg['model'] in safe,
                              'configured_backend_in_status': cfg['backend'] in safe,
                              'config_error': 'failed' in reply.lower()}))
            return
        if not args.prompt_file:
            raise RuntimeError('--prompt-file required')
        prompt = args.prompt_file.read_text(encoding='utf-8').strip()
        wire = 'ask_once ' + quoted(prompt)
        if len(wire.encode()) >= 510:
            raise RuntimeError('Prompt exceeds serial console limit')
        conn.reset_input_buffer()
        send_line(conn, wire)
        start = time.monotonic()
        chunks = bytearray()
        finish = None
        while time.monotonic() - start < 135:
            chunks.extend(conn.read(conn.in_waiting or 1))
            if b'assistant> ' in chunks or b'error> ' in chunks or b'receive failed:' in chunks:
                if finish is None:
                    finish = time.monotonic() + 2
            if finish and time.monotonic() > finish:
                break
        text = chunks.decode('utf-8', errors='replace').replace(cfg['api_key'], '[REDACTED]').replace('\r\n', '\n')
        (PRIVATE / ('minimax-' + args.label + '-serial.log')).write_text(text, encoding='utf-8')
        final = text.split('assistant> ', 1)[1].split('\napp> ', 1)[0].strip() if 'assistant> ' in text else None
        error = text.split('error> ', 1)[1].split('\napp> ', 1)[0].strip() if 'error> ' in text else None
        # Do not print reasoning trace; only final answer and tool event names.
        names = re.findall(r'(?:tool_call[^\n]*?name=|tool_start[^\n]*?name=)([\w]+)', text)
        report = {'elapsed_seconds': round(time.monotonic()-start, 2), 'final': final,
                  'error': error, 'tool_names': names,
                  'receive_timeout': 'receive failed:' in text, 'panic': 'Guru Meditation' in text}
        (PRIVATE / ('minimax-' + args.label + '-result.json')).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
