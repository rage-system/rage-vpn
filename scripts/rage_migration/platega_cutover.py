"""Temporarily store authenticated callbacks while switching the single Platega consumer."""

import argparse
import hashlib
import hmac
import json
import os
import sqlite3
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


def connect():
    db = sqlite3.connect(os.environ['PLATEGA_CUTOVER_DB'], timeout=10)
    db.execute('PRAGMA synchronous=FULL')
    db.execute("""CREATE TABLE IF NOT EXISTS events (
        seq integer PRIMARY KEY, digest text UNIQUE NOT NULL, merchant text NOT NULL,
        body blob NOT NULL, delivered integer NOT NULL DEFAULT 0)""")
    return db


class Receiver(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status):
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(b'{"status":"ok"}' if status == 200 else b'{}')

    def do_GET(self):
        self.reply(200 if self.path == '/platega-webhook' else 404)

    def do_POST(self):
        if self.path != '/platega-webhook':
            return self.reply(404)
        length = self.headers.get('Content-Length', '')
        if not length.isascii() or not length.isdecimal() or int(length) > 65536:
            return self.reply(400)
        merchant = self.headers.get('X-MerchantId', '')
        secret = self.headers.get('X-Secret', '')
        if not int(length) and not merchant and not secret:
            return self.reply(200)
        if not (
            hmac.compare_digest(merchant.encode(), os.environ['PLATEGA_MERCHANT_ID'].encode())
            and hmac.compare_digest(secret.encode(), os.environ['PLATEGA_SECRET'].encode())
        ):
            return self.reply(401)
        body = self.rfile.read(int(length))
        try:
            if len(body) != int(length) or not isinstance(json.loads(body), dict):
                return self.reply(400)
        except (ValueError, UnicodeError):
            return self.reply(400)
        try:
            with connect() as db:
                db.execute(
                    'INSERT INTO events(digest,merchant,body) VALUES(?,?,?) ON CONFLICT(digest) DO NOTHING',
                    (hashlib.sha256(body).hexdigest(), merchant, body),
                )
        except sqlite3.Error:
            return self.reply(503)
        return self.reply(200)


def replay(target):

    address = urlsplit(target)
    if (
        address.scheme != 'http'
        or address.hostname not in ('127.0.0.1', 'localhost')
        or address.path != '/platega-webhook'
    ):
        raise ValueError('replay requires the internal Platega handler')
    with connect() as db:
        while True:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT seq,merchant,body FROM events WHERE delivered=0 ORDER BY seq LIMIT 1').fetchone()
            if row is None:
                return
            seq, merchant, body = row
            if merchant != os.environ['PLATEGA_MERCHANT_ID']:
                raise ValueError('merchant changed')
            req = urllib.request.Request(
                target,
                data=body,
                headers={
                    'Content-Type': 'application/json',
                    'X-MerchantId': merchant,
                    'X-Secret': os.environ['PLATEGA_SECRET'],
                },
            )
            # A crash between upstream success and this commit causes a normal idempotent redelivery.
            with urllib.request.urlopen(req, timeout=20) as res:
                if res.status != 200 or json.load(res).get('status') != 'ok':
                    raise RuntimeError('upstream did not acknowledge the event')
            db.execute('UPDATE events SET delivered=1 WHERE seq=?', (seq,))
            db.commit()


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['capture', 'status', 'replay'])
    parser.add_argument('--target', default='http://127.0.0.1:18081/platega-webhook')
    args = parser.parse_args()
    if not os.environ.get('PLATEGA_MERCHANT_ID') or not os.environ.get('PLATEGA_SECRET'):
        raise SystemExit('missing provider credentials')
    if args.action == 'capture':
        with connect():
            pass
        ThreadingHTTPServer(('127.0.0.1', 18101), Receiver).serve_forever()
    elif args.action == 'replay':
        replay(args.target)
    else:
        with connect() as db:
            print('pending', db.execute('SELECT count(*) FROM events WHERE delivered=0').fetchone()[0])
