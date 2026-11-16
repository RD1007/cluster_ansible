"""Pure configuration assembly shared by all NUC monitoring entry points."""
from copy import deepcopy
import re
import shlex


MANAGED_JOBS = {'nuc-prometheus', 'nuc-host', 'nuc-alertmanager', 'temporary-host',
                'cxl-hosts-and-slurm', 'cxl-hosts-cpu', 'cxl-gpus', 'team-pdu',
                'cxl-slurm-controller'}


def prometheus_config(existing, catalog, scope, features, base):
    if scope not in ('full', 'booth', 'cpu', 'slurm', 'bmc'):
        raise ValueError('Unknown monitoring configuration scope: ' + scope)
    result = deepcopy(existing or {})
    current = result.get('scrape_configs', [])
    names = [job['job_name'] for job in current]
    if len(names) != len(set(names)):
        raise ValueError('Existing duplicate scrape jobs require review before publishing')
    rules = list(result.get('rule_files', []))
    requested_rules = []
    if scope == 'full':
        wanted = (['cxl-slurm-controller'] if features['slurm'] else [])
        wanted += ['nuc-prometheus', 'nuc-host', 'nuc-alertmanager']
        if not features['booth']:
            wanted += ['temporary-host']
        if features['competition']:
            wanted += ['cxl-hosts-and-slurm']
        if features['competition'] or features['booth']:
            wanted += ['cxl-gpus']
        if features['cpu'] and not features['competition']:
            wanted += ['cxl-hosts-cpu']
        if features['booth']:
            wanted += ['team-pdu']
        remove = MANAGED_JOBS
        result.update(deepcopy(base))
        requested_rules = list(base['rule_files'])
    elif scope == 'booth':
        wanted = ([] if 'cxl-hosts-and-slurm' in names else ['cxl-hosts-cpu'])
        wanted += ['cxl-gpus', 'team-pdu']
        remove = {'temporary-host', 'cxl-hosts-cpu', 'cxl-gpus', 'team-pdu'}
        requested_rules = ['/etc/prometheus/phoenix-cpu-alerts.yml', '/etc/prometheus/phoenix-pdu-alerts.yml']
    elif scope == 'cpu':
        if 'cxl-hosts-and-slurm' in names:
            raise ValueError('Full-cluster scraping already owns host metrics')
        wanted = ['cxl-hosts-cpu']
        remove = {'temporary-host', 'cxl-hosts-cpu'}
        requested_rules = ['/etc/prometheus/phoenix-cpu-alerts.yml']
    elif scope == 'slurm':
        wanted, remove = ['cxl-slurm-controller'], {'cxl-slurm-controller'}
    else:
        wanted, remove = [], set()
        requested_rules = ['/etc/prometheus/phoenix-bmc-alerts.yml']
    preserved = [deepcopy(job) for job in current if job['job_name'] not in remove]
    jobs = [deepcopy(catalog[name]) for name in wanted]
    result['scrape_configs'] = jobs + preserved if scope == 'full' else preserved + jobs
    result['rule_files'] = list(dict.fromkeys(requested_rules + rules if scope == 'full' else rules + requested_rules))
    return result


def exporter_args_safe(previous, proposed):
    def args(text):
        assignments = [word.split('=', 1)[1] for word in shlex.split(text, comments=True) if word.startswith('ARGS=')]
        return shlex.split(assignments[-1]) if assignments else []
    old, new = args(previous), args(proposed)
    for value in old:
        if value in new:
            continue
        if value.startswith('--collector.systemd.unit-include='):
            replacement = next((v for v in new if v.startswith('--collector.systemd.unit-include=')), '')
            pattern = r'^--collector\.systemd\.unit-include=\(([a-zA-Z0-9_|-]+)\)\.service$'
            before, after = re.fullmatch(pattern, value), re.fullmatch(pattern, replacement)
            if before and after and set(before[1].split('|')) <= set(after[1].split('|')):
                continue
        raise ValueError('Review existing exporter argument before replacing it: ' + value)
    return True


class FilterModule:
    def filters(self):
        return {'phoenix_prometheus_config': prometheus_config, 'phoenix_exporter_args_safe': exporter_args_safe}
