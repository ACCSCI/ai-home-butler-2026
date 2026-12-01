"""Local component tests, NOT evidence of a successful Nano agent repair."""
import http.client
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from device_service import DeviceServer, read_json, write_json


class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.config = self.root / 'config.json'
        self.token = 'local-test-token-not-a-deployed-secret'
        write_json(self.config, {'name': 'test', 'sensor_max_age_seconds': 15})
        write_json(self.root / 'lamp.json', {'on': False})
        write_json(self.root / 'sensor.json', {'temperature_c': 23.5, 'measured_at': time.time()})
        self.server = DeviceServer(('127.0.0.1', 0), self.root, self.config, self.token)
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.directory.cleanup()

    def request(self, method='GET', path='/health', data=None, token=None, raw=None):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        headers = {'Authorization': 'Bearer ' + token} if token else {}
        body = raw if raw is not None else json.dumps(data) if data is not None else None
        connection.request(method, path, body, headers)
        result = connection.getresponse()
        status, payload = result.status, json.loads(result.read())
        connection.close()
        return status, payload

    def test_health(self):
        self.assertEqual(self.request()[0], 200)

    def test_auth(self):
        for token in (None, 'wrong'):
            self.assertEqual(self.request(path='/devices', token=token)[0], 401)
            self.assertEqual(self.request('PUT', '/devices/lamp', {'on': True}, token)[0], 401)
        self.assertEqual(self.request(path='/devices', token=self.token)[0], 200)

    def test_lamp_persistent(self):
        for value in (True, False):
            self.assertEqual(self.request('PUT', '/devices/lamp', {'on': value}, self.token)[0], 200)
            self.assertIs(read_json(self.root / 'lamp.json')['on'], value)
            state = self.request(path='/devices', token=self.token)[1]
            self.assertIs(state['devices']['lamp']['on'], value)

    def test_bad_requests_do_not_change_state(self):
        for data in ({'on': 'true'}, {'on': 1}, {}, {'on': True, 'extra': 1}, []):
            self.assertEqual(self.request('PUT', '/devices/lamp', data, self.token)[0], 400)
        self.assertEqual(self.request('PUT', '/devices/lamp', token=self.token, raw='{')[0], 400)
        self.assertFalse(read_json(self.root / 'lamp.json')['on'])

    def test_stale_sensor_and_future_timestamp(self):
        for timestamp in (time.time() - 100, time.time() + 100):
            write_json(self.root / 'sensor.json', {'temperature_c': 23.5, 'measured_at': timestamp})
            status, payload = self.request()
            self.assertEqual(status, 503)
            self.assertFalse(payload['healthy'])

    def test_bad_config_and_repair(self):
        for cfg in ({'name': 'test', 'sensor_max_age_seconds': -1}, []):
            write_json(self.config, cfg)
            self.assertEqual(self.request()[0], 503)
        self.config.write_text('{', encoding='utf-8')
        self.assertEqual(self.request()[0], 503)
        write_json(self.config, {'name': 'test', 'sensor_max_age_seconds': 15})
        self.assertEqual(self.request()[0], 200)

    def test_missing_sensor(self):
        (self.root / 'sensor.json').unlink()
        self.assertEqual(self.request()[0], 503)

    def test_unknown_route(self):
        self.assertEqual(self.request(path='/repair')[0], 404)
        self.assertEqual(self.request('PUT', '/fault', {}, self.token)[0], 404)


if __name__ == '__main__':
    unittest.main()
