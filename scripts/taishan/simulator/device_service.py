"""Small, real HTTP device simulator; no repair or fault-injection endpoints.

Python 3.8+, standard library only. Files and systemd are the administration
surface: any SSH client can inspect/manage this application using normal tools.
"""
import argparse
import hmac
import json
import logging
import math
import os
from pathlib import Path
import tempfile
import threading
import urllib.parse
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + '.', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as output:
            json.dump(value, output, ensure_ascii=False)
            output.write('\n')
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def configuration(path):
    cfg = read_json(path)
    if not isinstance(cfg, dict):
        raise ValueError('configuration must be an object')
    if not isinstance(cfg.get('name'), str) or not cfg['name']:
        raise ValueError('name must be a nonempty string')
    ttl = cfg.get('sensor_max_age_seconds')
    if type(ttl) not in (int, float) or not math.isfinite(ttl) or not 1 <= ttl <= 3600:
        raise ValueError('sensor_max_age_seconds must be between 1 and 3600')
    return cfg


class DeviceServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, data_dir, config_path, token):
        if not token or len(token) < 24:
            raise ValueError('DEVICE_API_TOKEN must have at least 24 characters')
        self.data_dir = Path(data_dir)
        self.config_path = Path(config_path)
        self.token = token
        self.state_lock = threading.Lock()
        super().__init__(address, DeviceHandler)


class DeviceHandler(BaseHTTPRequestHandler):
    server_version = 'HomeDeviceSimulator/1.0'

    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, fmt, *args):
        # Never log Authorization or request bodies.
        logging.info('%s %s', self.client_address[0], fmt % args)

    def respond(self, status, body):
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def authorized(self):
        # Accept the standard bearer form and an equivalent space-free header.
        # The ESP32 console argv splitter cuts a command line at spaces, so a
        # call issued from the device CLI cannot carry "Bearer <token>".
        actual = self.headers.get('Authorization', '')
        expected = 'Bearer ' + self.server.token
        if hmac.compare_digest(actual.encode('utf-8'), expected.encode('utf-8')):
            return True
        if hmac.compare_digest(self.headers.get('X-Device-Token', ''),
                               self.server.token):
            return True
        self.respond(401, {'error': 'unauthorized'})
        return False

    def snapshot(self):
        cfg = configuration(self.server.config_path)
        sensor = read_json(self.server.data_dir / 'sensor.json')
        lamp = read_json(self.server.data_dir / 'lamp.json')
        if not isinstance(lamp, dict) or type(lamp.get('on')) is not bool:
            raise ValueError('invalid lamp state')
        if not isinstance(sensor, dict):
            raise ValueError('invalid sensor state')
        timestamp, temperature = sensor.get('measured_at'), sensor.get('temperature_c')
        if any(type(v) not in (int, float) or not math.isfinite(v)
               for v in (timestamp, temperature)):
            raise ValueError('invalid sensor values')
        age = time.time() - timestamp
        healthy = 0 <= age <= cfg['sensor_max_age_seconds']
        return {'name': cfg['name'], 'simulated': True, 'healthy': healthy,
                'devices': {'lamp': lamp, 'temperature': sensor},
                'sensor_age_seconds': round(age, 3)}

    def do_GET(self):
        if self.path not in ('/health', '/devices'):
            return self.respond(404, {'error': 'not_found'})
        if self.path == '/devices' and not self.authorized():
            return
        try:
            state = self.snapshot()
            if self.path == '/health':
                return self.respond(200 if state['healthy'] else 503,
                                    {'healthy': state['healthy'], 'simulated': True,
                                     'sensor_age_seconds': state['sensor_age_seconds']})
            self.respond(200, state)
        except (OSError, ValueError, TypeError, KeyError) as error:
            logging.error('Cannot read application state: %s', error)
            self.respond(503, {'error': 'state_unavailable', 'healthy': False})

    def do_PUT(self):
        # Accept /devices/lamp and /devices/lamp?on=true|false. The query form
        # exists for clients that cannot send a quoted JSON body (the ESP32
        # console argv splitter cuts a command line at spaces and strips
        # quotes).
        split = urllib.parse.urlsplit(self.path)
        if split.path != '/devices/lamp':
            return self.respond(404, {'error': 'not_found'})
        if not self.authorized():
            return
        try:
            query = urllib.parse.parse_qs(split.query)
            if 'on' in query:
                raw = query['on'][0].strip().lower()
                if raw not in ('true', 'false'):
                    raise ValueError('query on must be true or false')
                data = {'on': raw == 'true'}
            else:
                if self.headers.get('Transfer-Encoding'):
                    raise ValueError('chunked request not supported')
                length = int(self.headers.get('Content-Length', '0'))
                if not 1 <= length <= 1024:
                    raise ValueError('body must be 1..1024 bytes')
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict) or set(data) != {'on'} or type(data['on']) is not bool:
                    raise ValueError('expected object with boolean on')
        except (ValueError, UnicodeError, OSError):
            return self.respond(400, {'error': 'invalid_request'})
        try:
            with self.server.state_lock:
                configuration(self.server.config_path)
                state = {'on': data['on'], 'updated_at': time.time()}
                write_json(self.server.data_dir / 'lamp.json', state)
            self.respond(200, state)
        except (OSError, ValueError, TypeError):
            self.respond(503, {'error': 'state_unavailable'})


def collect(data_dir, interval):
    if not 0.1 <= interval <= 60:
        raise ValueError('interval must be between 0.1 and 60 seconds')
    while True:
        write_json(Path(data_dir) / 'sensor.json',
                   {'temperature_c': 23.5, 'measured_at': time.time(), 'simulated': True})
        time.sleep(interval)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('role', choices=('server', 'collector'))
    parser.add_argument('--data-dir', type=Path, required=True)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--bind', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--interval', type=float, default=2)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.role == 'collector':
        collect(args.data_dir, args.interval)
    else:
        if not args.config:
            parser.error('--config is required for server')
        configuration(args.config)
        server = DeviceServer((args.bind, args.port), args.data_dir, args.config,
                              os.environ.get('DEVICE_API_TOKEN', ''))
        logging.info('Listening on %s:%s', *server.server_address)
        server.serve_forever()


if __name__ == '__main__':
    main()

