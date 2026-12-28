"""Restricted SSH access to the CI-only BGE-M3 instance."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import signal
import subprocess
import time
import urllib.request

ROOT = Path(os.environ['RUNNER_TEMP']) / 'ogmemory-bge-tunnel'


def stop():
    pid = ROOT / 'pid'
    if pid.exists():
        try:
            os.kill(int(pid.read_text()), signal.SIGTERM)
        except ProcessLookupError:
            pass
    for name in ('key', 'config'):
        (ROOT / name).unlink(missing_ok=True)


def start():
    bundle = json.loads(os.environ['CI_BGE_SSH_CONFIG'])
    ROOT.mkdir(mode=0o700, exist_ok=True)
    ROOT.chmod(0o700)
    for name, value in (('key', bundle['private_key']), ('known_hosts', bundle['known_hosts'])):
        path = ROOT / name
        path.write_text(value, encoding='utf-8')
        path.chmod(0o600)
    bridge = json.loads(subprocess.check_output(
        ['docker', 'network', 'inspect', 'bridge'], text=True))[0]
    gateway = bridge['IPAM']['Config'][0]['Gateway']
    address = ipaddress.ip_address(gateway)
    if not address.is_private or address.is_loopback:
        raise RuntimeError('Expected a private Docker bridge gateway')
    config = (
        'Host ci-jump\n HostName 123.60.114.206\n Port 10008\n User ogm-ci-tunnel\n'
        'Host ci-blue\n HostName 20.20.21.183\n User ogm-ci-tunnel\n ProxyJump ci-jump\n'
        'Host *\n IdentityFile ' + str(ROOT / 'key') +
        '\n UserKnownHostsFile ' + str(ROOT / 'known_hosts') +
        '\n IdentitiesOnly yes\n BatchMode yes\n StrictHostKeyChecking yes\n'
        ' ConnectTimeout 15\n ServerAliveInterval 20\n ServerAliveCountMax 3\n'
    )
    (ROOT / 'config').write_text(config)
    log = (ROOT / 'connection.log').open('wb')
    process = subprocess.Popen(
        ['ssh', '-F', str(ROOT / 'config'), '-N', '-o', 'ExitOnForwardFailure=yes',
         '-L', gateway + ':18085:127.0.0.1:18085', 'ci-blue'],
        stdout=subprocess.DEVNULL, stderr=log)
    (ROOT / 'pid').write_text(str(process.pid))
    base = 'http://' + gateway + ':18085/v1'
    # Do not use outbound HTTP proxies for the local Docker bridge.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(45):
        if process.poll() is not None:
            raise RuntimeError('Restricted BGE SSH tunnel could not authenticate or forward')
        try:
            request = urllib.request.Request(
                base + '/embeddings',
                data=json.dumps({'model': 'bge-m3', 'input': ['CI tunnel check']}).encode(),
                headers={'Authorization': 'Bearer ' + bundle['embedding_api_key'],
                         'Content-Type': 'application/json'})
            with opener.open(request, timeout=5) as response:
                data = json.load(response)
            if len(data['data'][0]['embedding']) != 1024:
                raise RuntimeError('Unexpected BGE vector dimension')
            break
        except (OSError, ValueError, KeyError):
            time.sleep(2)
    else:
        raise RuntimeError('BGE tunnel readiness timeout')
    with open(os.environ['GITHUB_ENV'], 'a', encoding='utf-8') as env:
        env.write('EMBEDDING_BASE_URL=' + base + '\nEMBEDDING_MODEL=bge-m3\n')
        env.write('NO_PROXY=' + gateway + ',127.0.0.1,localhost\n')
        env.write('no_proxy=' + gateway + ',127.0.0.1,localhost\n')
    print('Restricted SSH tunnel ready; authenticated BGE-M3 returned 1024 dimensions')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['start', 'stop'])
    args = parser.parse_args()
    if args.action == 'stop':
        stop()
    else:
        try:
            start()
        except Exception:
            stop()
            raise

