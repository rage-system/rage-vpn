"""Resolve frozen legacy token hashes to unchanged native subscription identities.

No token issuing key, database writer, bot integration, or external redirect target.
Access and expiry are enforced by the current native subscription endpoint.
"""

import base64
import hashlib
import http.client
import http.server
import json
import os
import pathlib
import re
import socketserver
import threading
import urllib.parse


TOKEN_PATH = re.compile(r'/sub/([A-Za-z0-9_-]{43})\Z')
SHORT_ID = re.compile(r'[A-Za-z0-9_-]{1,128}\Z')
SUFFIX = {'json': '/json', 'mihomo': '/mihomo', 'singbox': '/singbox', 'base64': '', 'links': ''}
COPY_HEADERS = {
    'content-type',
    'content-disposition',
    'subscription-userinfo',
    'profile-title',
    'profile-update-interval',
    'support-url',
    'profile-web-page-url',
    'announce',
}
FORWARD_HEADERS = {'accept', 'x-hwid', 'x-device-os', 'x-ver-os', 'x-device-model', 'x-ver', 'x-real-ip'}


def select_format(requested, ua):
    if requested in SUFFIX:
        return requested
    if re.match(r'rabbit[ -]?hole(?:[ /]|$)', ua.strip(), re.IGNORECASE):
        return 'mihomo'
    if re.match(r'karing/', ua.strip(), re.IGNORECASE):
        return 'singbox'
    return 'json' if re.match(r'(?:happ/|incy(?:/|-)|v2rayn/|v2raytun(?:/|-))', ua.strip(), re.IGNORECASE) else 'links'


def resolve_alias(path, aliases):
    match = TOKEN_PATH.fullmatch(path)
    if not match:
        return None
    return aliases.get(hashlib.sha256(match[1].encode('ascii')).hexdigest())


def decode_links(data):
    compact = b''.join(data.split())
    decoded = base64.b64decode(compact, validate=True)
    if base64.b64encode(decoded).rstrip(b'=') != compact.rstrip(b'='):
        raise ValueError('noncanonical_feed')
    lines = decoded.decode('utf-8').strip().splitlines()
    if not lines or not all(re.match(r'^(vless|trojan|ss)://', line) for line in lines):
        raise ValueError('unexpected_feed')
    return decoded


def native_json_links(data):
    """Export direct VLESS/TCP/Reality endpoints when native URI hosts are hidden.

    A URI carries connection parameters only; routing, balancing and client-side
    fragmentation remain available in the unchanged full JSON subscription.
    Reject other transports instead of silently constructing a broken endpoint.
    """
    configs = json.loads(data)
    if not isinstance(configs, list):
        configs = [configs]
    links = {}
    for config in configs:
        for outbound in config.get('outbounds', []):
            if outbound.get('protocol') in ('freedom', 'blackhole', 'dns'):
                continue
            stream = outbound.get('streamSettings', {})
            if (
                outbound.get('protocol') != 'vless'
                or stream.get('network') not in ('tcp', 'raw')
                or stream.get('security') != 'reality'
            ):
                raise ValueError('unsupported_uri_transport')
            if stream.get('tcpSettings', {}).get('header', {}).get('type', 'none') != 'none':
                raise ValueError('unsupported_tcp_header')
            reality = stream['realitySettings']
            for server in outbound['settings']['vnext']:
                address = server['address']
                if not re.fullmatch(r'[A-Za-z0-9.:-]+', address) or address in ('0.0.0.0', '::'):
                    raise ValueError('invalid_uri_server')
                port = int(server['port'])
                if not 1 <= port <= 65535:
                    raise ValueError('invalid_uri_port')
                for user in server['users']:
                    if not re.fullmatch(r'[0-9A-Fa-f-]{36}', user['id']):
                        raise ValueError('invalid_uri_identity')
                    params = {
                        'encryption': user.get('encryption', 'none'),
                        'type': 'tcp',
                        'security': 'reality',
                        'sni': reality['serverName'],
                        'fp': reality.get('fingerprint', 'chrome'),
                        'pbk': reality['publicKey'],
                        'sid': reality.get('shortId', ''),
                    }
                    if user.get('flow'):
                        params['flow'] = user['flow']
                    if reality.get('spiderX'):
                        params['spx'] = reality['spiderX']
                    host = '[' + address + ']' if ':' in address else address
                    stem = 'vless://' + user['id'] + '@' + host + ':' + str(port) + '?' + urllib.parse.urlencode(params)
                    links[stem] = stem + '#' + urllib.parse.quote('RAGE | ' + address)
    if not links:
        raise ValueError('empty_native_json')
    return ('\n'.join(links.values()) + '\n').encode()


def empty_singbox(data):
    config = json.loads(data)
    if not isinstance(config, dict):
        return False
    outbounds = config.get('outbounds', [])
    return any(o.get('type') in ('selector', 'urltest') and not o.get('outbounds') for o in outbounds) and all(
        o.get('type') in ('selector', 'urltest', 'direct', 'block', 'dns') for o in outbounds
    )


def fill_singbox(template, native_json):
    """Fill an empty native Sing-box template from the same authorized JSON feed.

    Keep the native DNS, inbounds and route rules. Only TCP/Reality endpoint
    parameters are portable; Xray-specific routing and fragmentation are not.
    """
    if not empty_singbox(template):
        raise ValueError('singbox_not_empty')
    config = json.loads(template)
    groups = config['outbounds']
    known_tags = {o['tag'] for o in groups}
    endpoints = []
    for line in native_json_links(native_json).decode().splitlines():
        uri = urllib.parse.urlsplit(line)
        params = urllib.parse.parse_qs(uri.query, keep_blank_values=True)
        if params['encryption'][0] != 'none' or params.get('flow', [''])[0] not in ('', 'xtls-rprx-vision'):
            raise ValueError('unsupported_singbox_vless')
        tag = 'rage-endpoint-' + hashlib.sha256(line.encode()).hexdigest()[:16]
        if tag in known_tags:
            raise ValueError('duplicate_singbox_tag')
        known_tags.add(tag)
        endpoint = {
            'type': 'vless',
            'tag': tag,
            'server': uri.hostname,
            'server_port': uri.port,
            'uuid': uri.username,
            'packet_encoding': 'xudp',
            'tls': {
                'enabled': True,
                'server_name': params['sni'][0],
                'utls': {'enabled': True, 'fingerprint': params['fp'][0]},
                'reality': {'enabled': True, 'public_key': params['pbk'][0], 'short_id': params['sid'][0]},
            },
        }
        if params.get('flow', [''])[0]:
            endpoint['flow'] = params['flow'][0]
        endpoints.append(endpoint)
    tags = [o['tag'] for o in endpoints]
    filled = set()
    for group in groups:
        if group['type'] in ('selector', 'urltest') and not group.get('outbounds'):
            group['outbounds'] = tags[:]
            filled.add(group['tag'])
    for group in groups:
        if (
            group['type'] == 'selector'
            and group['tag'] not in filled
            and filled.intersection(group.get('outbounds', []))
        ):
            group['outbounds'].extend(tags)
        if group['type'] in ('selector', 'urltest'):
            if not group.get('outbounds') or any(tag not in known_tags for tag in group['outbounds']):
                raise ValueError('invalid_singbox_group')
    config['outbounds'].extend(endpoints)
    return json.dumps(config, ensure_ascii=False, separators=(',', ':')).encode()


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, address, aliases):
        self.aliases = aliases
        self.slots = threading.BoundedSemaphore(32)
        super().__init__(address, Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            request.close()
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        pass  # Never log request targets, tokens or client addresses.


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, *args):
        pass

    def reply(self, status, headers=None, body=b''):
        self.send_response_only(status)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.send_header('Cache-Control', 'private, no-store')
        self.send_header('Vary', 'User-Agent, X-HWID')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Connection', 'close')
        self.end_headers()
        self.close_connection = True
        if self.command != 'HEAD':
            self.wfile.write(body)

    def redirect(self, target='/'):
        self.reply(302, {'Location': target})

    def handle_request(self):
        if self.command not in ('GET', 'HEAD'):
            return self.reply(405) if self.path.startswith('/api/sub/') else self.redirect()
        parsed = urllib.parse.urlsplit(self.path)
        short = resolve_alias(parsed.path, self.server.aliases)
        direct = re.fullmatch(r'/api/sub/([A-Za-z0-9_-]{1,128})(?:/(singbox|mihomo|base64|links))?', parsed.path)
        if direct:
            short = direct[1]
        if not short or parsed.netloc:
            return self.redirect()
        params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True, max_num_fields=32)
        ua = self.headers.get('User-Agent', '')
        if re.match(r'(mozilla/|opera/)', ua.strip(), re.IGNORECASE) and 'format' not in params and not direct:
            return self.redirect('/api/sub/' + short)
        fmt = select_format(params.get('format', [None])[0], ua)
        if direct:
            explicit = direct[2] or params.get('format', [None])[0]
            if explicit in SUFFIX:
                fmt = explicit
            elif re.match(r'(karing|sing-box|singbox)', ua, re.IGNORECASE):
                fmt = 'singbox'
            elif re.match(r'(rabbit[ -]?hole|mihomo|clash)', ua, re.IGNORECASE):
                fmt = 'mihomo'
            else:
                fmt = 'base64'
        headers = {k: v for k, v in self.headers.items() if k.lower() in FORWARD_HEADERS}
        headers.update(
            {
                'Host': 'sub.vpnrage.ru',
                'X-Forwarded-Proto': 'https',
                'X-Forwarded-Host': 'sub.vpnrage.ru',
                'X-Forwarded-For': self.headers.get('X-Real-IP', '127.0.0.1'),
                'User-Agent': 'RageLegacyLinks/1.0' if fmt in ('links', 'base64') else ua,
            }
        )
        conn = http.client.HTTPConnection('127.0.0.1', 3012, timeout=15)
        try:
            # A GET also supplies the correct length for legacy HEAD responses.
            conn.request('GET', '/api/sub/' + short + SUFFIX[fmt], headers=headers)
            upstream = conn.getresponse()
            body = upstream.read(8 * 1024 * 1024 + 1)
            if len(body) > 8 * 1024 * 1024:
                raise ValueError('feed_too_large')
            if upstream.status == 403 or (direct and upstream.status != 200):
                return self.reply(
                    upstream.status, {k: v for k, v in upstream.getheaders() if k.lower() == 'x-hwid-limit-reached'}
                )
            if upstream.status in (400, 401, 404, 405, 410, 502) or 300 <= upstream.status < 400:
                return self.redirect()
            copied = {k: v for k, v in upstream.getheaders() if k.lower() in COPY_HEADERS}
            uri_fallback = fmt in ('links', 'base64') and upstream.status == 200 and not body.strip()
            singbox_fallback = fmt == 'singbox' and upstream.status == 200 and empty_singbox(body)
            if uri_fallback or singbox_fallback:
                conn.close()
                conn = http.client.HTTPConnection('127.0.0.1', 3012, timeout=15)
                conn.request('GET', '/api/sub/' + short + '/json', headers=headers)
                fallback = conn.getresponse()
                payload = fallback.read(8 * 1024 * 1024 + 1)
                if fallback.status != 200 or len(payload) > 8 * 1024 * 1024:
                    raise ValueError('native_json_unavailable')
                body = fill_singbox(body, payload) if singbox_fallback else base64.b64encode(native_json_links(payload))
            if fmt == 'links' and upstream.status == 200:
                body = decode_links(body)
                copied = {k: v for k, v in copied.items() if k.lower() != 'content-type'}
                copied['Content-Type'] = 'text/plain; charset=utf-8'
            return self.reply(upstream.status, copied, body)
        finally:
            conn.close()

    def dispatch(self):
        try:
            self.handle_request()
        except (ValueError, KeyError, TypeError, OSError, http.client.HTTPException):
            self.reply(503, {'Content-Type': 'text/plain'}, b'Service temporarily unavailable\n')

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = dispatch


def main():
    filename = pathlib.Path(os.environ['CREDENTIALS_DIRECTORY']) / 'aliases'
    aliases = json.loads(filename.read_text(encoding='utf-8'))
    if not isinstance(aliases, dict) or not aliases or len(aliases) > 100000:
        raise ValueError('invalid_alias_map')
    if any(
        not re.fullmatch(r'[0-9a-f]{64}', key) or not isinstance(value, str) or not SHORT_ID.fullmatch(value)
        for key, value in aliases.items()
    ):
        raise ValueError('invalid_alias_entry')
    Server(('127.0.0.1', 3011), aliases).serve_forever()


if __name__ == '__main__':
    main()
