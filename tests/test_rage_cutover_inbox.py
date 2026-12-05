import os
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from scripts.rage_migration.platega_cutover import Receiver, connect, replay


def test_ack_only_after_durable_capture_and_single_replay(tmp_path, monkeypatch):
    for k, v in {
        'PLATEGA_CUTOVER_DB': str(tmp_path / 'events.db'),
        'PLATEGA_SECRET': 'test-secret',
        'PLATEGA_MERCHANT_ID': 'test-merchant',
    }.items():
        monkeypatch.setenv(k, v)

    class Consumer(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.headers['X-Secret'] == os.environ['PLATEGA_SECRET']
            self.server.bodies.append(self.rfile.read(int(self.headers['Content-Length'])))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')

        def log_message(self, *args):
            pass

    with (
        ThreadingHTTPServer(('127.0.0.1', 0), Receiver) as capture,
        ThreadingHTTPServer(('127.0.0.1', 0), Consumer) as sink,
    ):
        sink.bodies = []
        for server in (capture, sink):
            threading.Thread(target=server.serve_forever, daemon=True).start()

        def send(headers):
            req = urllib.request.Request(
                f'http://127.0.0.1:{capture.server_port}/platega-webhook', data=b'{"id":"test"}', headers=headers
            )
            with urllib.request.urlopen(req, timeout=2) as res:
                return res.status

        try:
            with pytest.raises(urllib.error.HTTPError) as err:
                send({})
            assert err.value.code == 401
            for _ in range(2):
                assert send({'X-Secret': 'test-secret', 'X-MerchantId': 'test-merchant'}) == 200
            with connect() as db:
                assert db.execute('select count(*) from events where delivered=0').fetchone() == (1,)
            for _ in range(2):
                replay(f'http://127.0.0.1:{sink.server_port}/platega-webhook')
            assert sink.bodies == [b'{"id":"test"}']
        finally:
            capture.shutdown()
            sink.shutdown()


def test_rejected_receipt_does_not_block_recovery(tmp_path, monkeypatch):
    for key, value in {
        'PLATEGA_CUTOVER_DB': str(tmp_path / 'events.db'),
        'PLATEGA_SECRET': 'test-secret',
        'PLATEGA_MERCHANT_ID': 'test-merchant',
    }.items():
        monkeypatch.setenv(key, value)
    with connect() as db:
        db.executemany(
            'INSERT INTO events(digest,merchant,body) VALUES(?,?,?)',
            [('first', 'test-merchant', b'first'), ('second', 'test-merchant', b'second')],
        )
    seen = []

    class Consumer(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers['Content-Length']))
            seen.append(body)
            self.send_response(400 if body == b'first' else 200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(('127.0.0.1', 0), Consumer) as sink:
        threading.Thread(target=sink.serve_forever, daemon=True).start()
        try:
            with pytest.raises(RuntimeError, match='unacknowledged'):
                replay(f'http://127.0.0.1:{sink.server_port}/platega-webhook')
        finally:
            sink.shutdown()
    assert seen == [b'first', b'second']
    with connect() as db:
        assert db.execute('SELECT delivered,body FROM events ORDER BY seq').fetchall() == [(0, b'first'), (1, b'{}')]
