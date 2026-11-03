"""Run local check commands with no-op forwarders; never start Agent services.

Agent 7.82.3's check command requires IPC artifacts even without a daemon.
Generate throwaway artifacts in a private temporary directory, not the
Agent's production IPC directory. No API key or organization is required.
"""
import ctypes
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile

import yaml


def json_result(output):
    decoder = json.JSONDecoder()
    for pos, char in enumerate(output):
        if char != '[':
            continue
        try:
            data, _ = decoder.raw_decode(output[pos:])
            if isinstance(data, list) and data and 'runner' in data[0]:
                return data
        except (ValueError, TypeError):
            pass
    raise RuntimeError('Check did not return JSON runner results: ' + output[-1500:])


def main():
    root = Path('/etc/datadog-agent')
    config = yaml.safe_load((root / 'datadog.yaml').read_text())
    assert config['site'] == 'us5.datadoghq.com'
    assert not config.get('api_key')
    assert not config.get('logs_enabled')
    assert not config.get('gpu', {}).get('enabled')
    for file in root.rglob('*.yaml'):
        # Parse active and prepared profiles, including package defaults.
        yaml.safe_load(file.read_text())
    nvml = ctypes.CDLL('libnvidia-ml.so.1')
    assert nvml.nvmlInit_v2() == 0
    try:
        count = ctypes.c_uint()
        assert nvml.nvmlDeviceGetCount_v2(ctypes.byref(count)) == 0
        assert count.value == 4, count.value
    finally:
        nvml.nvmlShutdown()
    assert Path('/sys/kernel/btf/vmlinux').is_file()
    results = {'yaml': 'valid', 'nvml_gpus': count.value, 'btf': True, 'checks': {}}
    with tempfile.TemporaryDirectory(prefix='dd-offline-check-') as temp:
        temp = Path(temp)
        (temp / 'auth_token').write_text(secrets.token_hex(32))
        subprocess.run([
            'openssl', 'req', '-x509', '-newkey', 'ec', '-pkeyopt',
            'ec_paramgen_curve:prime256v1', '-noenc', '-days', '1',
            '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost,IP:127.0.0.1',
            '-keyout', str(temp / 'key'), '-out', str(temp / 'cert')
        ], check=True, capture_output=True)
        # Agent expects SEC1 EC PRIVATE KEY, not PKCS8 PRIVATE KEY.
        subprocess.run(['openssl', 'ec', '-in', str(temp / 'key'),
                        '-out', str(temp / 'ec-key')], check=True, capture_output=True)
        (temp / 'ipc_cert.pem').write_bytes((temp / 'cert').read_bytes() + (temp / 'ec-key').read_bytes())
        env = dict(os.environ, DD_AUTH_TOKEN_FILE_PATH=str(temp / 'auth_token'),
                   DD_IPC_CERT_FILE_PATH=str(temp / 'ipc_cert.pem'))
        for check in ['cpu', 'memory', 'network', 'uptime', 'disk', 'process', 'slurm', 'cluster_mounts']:
            proc = subprocess.run(['datadog-agent', 'check', check, '--json'],
                                  env=env, capture_output=True, text=True, timeout=90)
            if proc.returncode:
                raise RuntimeError(check + ': ' + (proc.stderr + proc.stdout)[-3000:])
            data = json_result(proc.stdout)
            for instance in data:
                runner = instance['runner']
                assert runner.get('TotalRuns', 0) > 0, (check, runner)
                assert runner.get('TotalErrors', 0) == 0, (check, runner)
                assert not runner.get('LastError'), (check, runner)
                for service in instance.get('aggregator', {}).get('service_checks', []):
                    assert service.get('status') == 0, (check, service)
            results['checks'][check] = {'instances': len(data), 'errors': 0}
    print(json.dumps(results, sort_keys=True))


if __name__ == '__main__':
    main()
