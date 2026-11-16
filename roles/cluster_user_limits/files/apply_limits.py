#!/usr/bin/env python3
"""Validate all limits first; opt-in sacctmgr only, never start Slurm daemons."""
import argparse
import json
import re
import subprocess
import sys

KEYS = ('cpus_per_job', 'cpus_total', 'memory_mb_per_job', 'memory_mb_total',
        'gpus_per_job', 'gpus_total', 'running_jobs', 'submitted_jobs', 'wall_minutes')
NAME = re.compile(r'^[a-z][a-z0-9_]{0,30}$')


def commands(config):
    cluster = config['cluster']
    assert NAME.fullmatch(cluster)
    plans = []
    for u in config['users']:
        name, limits = u['name'], u['limits']
        assert NAME.fullmatch(name) and name not in ('root', 'gatech')
        assert u['kind'] in ('team', 'guest')
        assert isinstance(limits, dict), 'Explicit limits policy required'
        unlimited = limits.get('unlimited', False)
        assert type(unlimited) is bool
        assert not unlimited or u['kind'] == 'team', 'Only team identities may have unlimited limits'
        if unlimited:
            assert set(limits) == {'unlimited', 'partitions'}, 'Do not mix unlimited and finite limits'
        else:
            for k in KEYS:
                assert type(limits.get(k)) is int and limits[k] >= (0 if k.startswith('gpus_') else 1), k
            for stem in ('cpus', 'memory_mb', 'gpus'):
                assert limits[stem + '_per_job'] <= limits[stem + '_total']
            assert limits['running_jobs'] <= limits['submitted_jobs']
        assert limits['partitions'] and all(NAME.fullmatch(p) for p in limits['partitions'])
        account = config['accounts'][u['kind']]
        assert NAME.fullmatch(account)
        qos = 'user_' + name
        if unlimited:
            # Explicitly clear earlier caps; zero would deny resources rather than remove a limit.
            settings = ['MaxTRESPerJob=cpu=-1,mem=-1,gres/gpu=-1',
                        'MaxTRESPerUser=cpu=-1,mem=-1,gres/gpu=-1',
                        'MaxWall=-1', 'MaxJobsPerUser=-1', 'MaxSubmitJobsPerUser=-1']
        else:
            tres = lambda suffix: 'cpu=%d,mem=%dM,gres/gpu=%d' % (
                limits['cpus_' + suffix], limits['memory_mb_' + suffix], limits['gpus_' + suffix])
            wall = '%d:%02d:00' % divmod(limits['wall_minutes'], 60)
            settings = ['MaxTRESPerJob=' + tres('per_job'), 'MaxTRESPerUser=' + tres('total'),
                        'MaxWall=' + wall, 'MaxJobsPerUser=' + str(limits['running_jobs']),
                        'MaxSubmitJobsPerUser=' + str(limits['submitted_jobs'])]
        plans.append(dict(name=name, account=account, qos=qos, partitions=limits['partitions'], settings=settings))
    return plans


def query(*args):
    return subprocess.check_output(['sacctmgr', '-nP', *args], text=True, timeout=30).splitlines()


def preflight(config, plans):
    """Read-only checks before either OS or accounting enrollment."""
    cluster = config['cluster']
    assert cluster in [line.rstrip('|') for line in query('show', 'cluster', 'format=Cluster')], 'Cluster missing'
    control = subprocess.check_output(['scontrol', 'show', 'config'], text=True, timeout=30)
    enforcement = re.search(r'^AccountingStorageEnforce\s*=\s*(.*)$', control, re.M)
    assert enforcement and {'limits', 'qos'} <= set(enforcement[1].strip().lower().split(',')), (
        'Controller must already enforce accounting limits and QOS; enrollment does not reconfigure it')
    partitions = subprocess.check_output(['scontrol', 'show', 'partition', '-o'], text=True, timeout=30)
    known = set(re.findall(r'(?:^|\s)PartitionName=(\S+)', partitions))
    associations = query('show', 'assoc', 'format=User,QOS')
    for plan in plans:
        assert set(plan['partitions']) <= known, 'Unknown partition for ' + plan['name']
        rows = query('show', 'assoc', 'where', 'Cluster=' + cluster, 'User=' + plan['name'], 'format=Account,Partition')
        for row in rows:
            account, partition = row.split('|')[:2]
            assert account == plan['account'] and partition in plan['partitions'], (
                'Review alternate associations before enrollment', plan['name'], account, partition)
        for row in associations:
            user, qos = row.split('|')[:2]
            assert user == plan['name'] or plan['qos'] not in qos.split(','), (
                'Requested per-user QOS is used by another identity; refusing to change it', plan['qos'], user)


def verify(config, plans):
    """Check selected associations and reject an alternate QOS access path."""
    for plan in plans:
        rows = query('show', 'assoc', 'where', 'Cluster=' + config['cluster'],
                     'User=' + plan['name'], 'format=Account,Partition,QOS,DefaultQOS')
        actual = [row.split('|')[:4] for row in rows]
        expected = [[plan['account'], partition, plan['qos'], plan['qos']] for partition in plan['partitions']]
        assert sorted(actual) == sorted(expected), ('Association verification failed', plan['name'], actual)
        user = query('show', 'user', 'where', 'Name=' + plan['name'], 'format=DefaultAccount,AdminLevel')
        assert len(user) == 1 and user[0].split('|')[:2] == [plan['account'], 'None'], (
            'User default account/admin-level verification failed', plan['name'])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('configuration', help='JSON file, or - for standard input')
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--preflight', action='store_true')
    mode.add_argument('--verify', action='store_true')
    a = p.parse_args()
    if a.configuration == '-':
        config = json.load(sys.stdin)
    else:
        with open(a.configuration) as f:
            config = json.load(f)
    plans = commands(config)  # All validation completes before the first RPC/mutation.
    if a.preflight:
        preflight(config, plans)
        print(json.dumps({'preflight': 'passed', 'plans': plans}, indent=2)); return
    if a.verify:
        verify(config, plans)
        print('Selected user associations and QOS access verified'); return
    if not a.apply:
        print(json.dumps(plans, indent=2)); return
    preflight(config, plans)
    cluster = config['cluster']
    qos_names = {row.rstrip('|') for row in query('show', 'qos', 'format=Name')}
    accounts = {row.rstrip('|') for row in query('show', 'account', 'format=Account')}
    def run(*args):
        result = subprocess.check_output(['sacctmgr', '-i', *args], text=True, timeout=30)
        if 'Nothing' not in result and 'nothing' not in result:
            print('CHANGED', result.strip())
    for plan in plans:
        name, account, qos = plan['name'], plan['account'], plan['qos']
        if account not in accounts:
            run('add', 'account', account, 'Cluster=' + cluster); accounts.add(account)
        if qos not in qos_names:
            run('add', 'qos', qos); qos_names.add(qos)
        run('modify', 'qos', 'where', 'Name=' + qos, 'set', *plan['settings'])
        present = {row.split('|')[0] for row in query('show', 'assoc', 'where', 'Cluster=' + cluster,
                                                    'User=' + name, 'Account=' + account, 'format=Partition')}
        for partition in plan['partitions']:
            if partition not in present:
                run('add', 'user', name, 'Cluster=' + cluster, 'Account=' + account, 'Partition=' + partition)
        run('modify', 'user', 'where', 'Name=' + name, 'set', 'AdminLevel=None')
        run('modify', 'user', 'where', 'Name=' + name, 'Cluster=' + cluster, 'Account=' + account,
            'set', 'QOS=' + qos, 'DefaultQOS=' + qos)
        run('modify', 'user', 'where', 'Name=' + name, 'set', 'DefaultAccount=' + account)
    verify(config, plans)


if __name__ == '__main__':
    main()
