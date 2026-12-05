import importlib.util
import json
from pathlib import Path


spec = importlib.util.spec_from_file_location('rage_compat', Path('docker/subscription-origin/compat.py'))
compat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compat)


def test_empty_selector_receives_only_verified_native_endpoints():
    identity = '00000000-0000-4000-8000-000000000001'
    template = json.dumps(
        {'outbounds': [{'type': 'selector', 'tag': 'proxy', 'outbounds': []}, {'type': 'direct', 'tag': 'direct'}]}
    ).encode()
    native = json.dumps(
        [
            {
                'outbounds': [
                    {
                        'protocol': 'vless',
                        'streamSettings': {
                            'network': 'tcp',
                            'security': 'reality',
                            'realitySettings': {'serverName': 'vpn.example', 'publicKey': 'example', 'shortId': '00'},
                        },
                        'settings': {'vnext': [{'address': 'vpn.example', 'port': 443, 'users': [{'id': identity}]}]},
                    }
                ]
            }
        ]
    ).encode()
    groups = json.loads(compat.fill_singbox(template, native))['outbounds']
    endpoints = [g for g in groups if g['type'] == 'vless']
    assert [g['uuid'] for g in endpoints] == [identity]
    assert groups[0]['outbounds'] == [endpoints[0]['tag']]
    assert not compat.empty_singbox(json.dumps({'outbounds': groups}).encode())
