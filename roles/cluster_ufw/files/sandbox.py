#!/usr/bin/env python3
"""Exercise real UFW in private network/mount namespaces and a private chroot.

Only scratch files and isolated kernel rules are changed. No host interfaces,
configuration, services or systemd bus are attached to the test environment.
"""
import argparse
import importlib.util
import json
import os
import re
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid

spec = importlib.util.spec_from_file_location('current', Path(__file__).with_name('current.py'))
current = importlib.util.module_from_spec(spec); spec.loader.exec_module(current)


def run(*args, **kwargs):
    try:
        return subprocess.run(args, check=True, text=True, capture_output=True, timeout=30, **kwargs)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(str(args) + ': ' + error.stdout + error.stderr) from error


def private_root(root, baseline):
    for name in ('usr', 'bin', 'sbin', 'lib', 'lib64'):
        source = Path('/') / name; dest = root / name
        if source.is_symlink(): dest.symlink_to(os.readlink(source))
        elif source.exists():
            dest.mkdir(); run('mount', '--bind', str(source), str(dest))
            run('mount', '-o', 'remount,bind,ro', str(dest))
    for name in ('etc/default', 'etc/systemd/system', 'proc', 'dev', 'run', 'var/lib',
                 'var/log', 'var/backups', 'tmp', 'root', 'opt/phoenix-firewall'):
        (root / name).mkdir(parents=True, exist_ok=True)
    for name in ('ufw', 'alternatives'):
        shutil.copytree('/etc/' + name, root / 'etc' / name, symlinks=True)
    for name in ('passwd', 'group', 'protocols', 'services', 'os-release'):
        source = Path('/etc') / name
        if source.exists(): shutil.copy(source, root / 'etc' / name)
    for name, content in baseline['files'].items(): (root / 'etc/ufw' / name).write_text(content)
    (root / 'etc/default/ufw').write_text(baseline['defaults'])
    os.mknod(root / 'dev/null', 0o20666, os.makedev(1, 3))
    run('mount', '-t', 'proc', 'proc', str(root / 'proc'))
    for name in current.BUNDLE_FILES:
        shutil.copy(Path(__file__).with_name(name),root/'opt/phoenix-firewall'/name)
    if baseline['boot_enabled']=='enabled':
        wants=root/'etc/systemd/system/multi-user.target.wants'
        wants.mkdir();(wants/'ufw.service').symlink_to('/usr/lib/systemd/system/ufw.service')
    for unit in ('phoenix-firewall-rollback@.service','phoenix-firewall-rollback@.timer'):
        shutil.copy(Path(__file__).with_name(unit),root/'etc/systemd/system'/unit)
    run('chroot',str(root),'systemd-analyze','verify','phoenix-firewall-rollback@initial.service','phoenix-firewall-rollback@initial.timer')


def child():
    p = subprocess.Popen(['unshare', '--net', 'python3', '-u', '-c',
                          'import time; print("ready",flush=True); time.sleep(300)'],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.stdout.readline().strip() != 'ready': raise RuntimeError('Could not create client namespace')
    return p


def inside(pid, *args, **kwargs): return run('nsenter', '-t', str(pid), '-n', *args, **kwargs)


def link(pid, host_name, child_name, host_ip, client_ip):
    run('ip', 'link', 'add', host_name, 'type', 'veth', 'peer', 'name', child_name)
    run('ip', 'link', 'set', child_name, 'netns', str(pid))
    run('ip', 'address', 'add', host_ip, 'dev', host_name)
    run('ip', 'link', 'set', host_name, 'up')
    inside(pid, 'ip', 'link', 'set', 'lo', 'up')
    inside(pid, 'ip', 'address', 'add', client_ip, 'dev', child_name)
    inside(pid, 'ip', 'link', 'set', child_name, 'up')


SERVER = r'''
import json,socket,threading,time,sys
ips=json.loads(sys.argv[1]);interfaces=json.loads(sys.argv[2])
ports=[22,53,111,2049,3000,6817,6818,6819,9100,9835,4443,50000]
def tcp(s):
 while True:
  c,a=s.accept()
  try:c.sendall(a[0].encode())
  finally:c.close()
def udp(s):
 while True:
  b,a=s.recvfrom(4096)
  try:s.sendto(b,a)
  except OSError:pass
for family,bind in [(socket.AF_INET,'0.0.0.0'),(socket.AF_INET6,'::')]:
 for port in ports:
  s=socket.socket(family,socket.SOCK_STREAM)
  s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
  if family==socket.AF_INET6:s.setsockopt(socket.IPPROTO_IPV6,socket.IPV6_V6ONLY,1)
  s.bind((bind,port));s.listen();threading.Thread(target=tcp,args=(s,),daemon=True).start()
 for port in [53,67,111,123,1900,5353,50001]:
  s=socket.socket(family,socket.SOCK_DGRAM)
  if family==socket.AF_INET6:s.setsockopt(socket.IPPROTO_IPV6,socket.IPV6_V6ONLY,1)
  s.bind((bind,port))
  if family==socket.AF_INET and port in [1900,5353]:
   group='224.0.0.251' if port==5353 else '239.255.255.250'
   for ip in ips:
    s.setsockopt(socket.IPPROTO_IP,socket.IP_ADD_MEMBERSHIP,socket.inet_aton(group)+socket.inet_aton(ip))
  if family==socket.AF_INET6 and port in [1900,5353]:
   import struct
   group='ff02::fb' if port==5353 else 'ff02::f'
   for interface in interfaces:
    s.setsockopt(socket.IPPROTO_IPV6,socket.IPV6_JOIN_GROUP,socket.inet_pton(socket.AF_INET6,group)+struct.pack('@I',socket.if_nametoindex(interface)))
  threading.Thread(target=udp,args=(s,),daemon=True).start()
print('ready',flush=True);time.sleep(300)
'''
PROBE = r'''
import json,socket,sys
c=json.loads(sys.argv[1]);family=socket.AF_INET6 if ':' in c['source'] else socket.AF_INET
s=socket.socket(family,socket.SOCK_STREAM if c['proto']=='tcp' else socket.SOCK_DGRAM);s.settimeout(.35)
s.bind((c['source'],0))
try:
 if c['proto']=='tcp':s.connect((c['dest'],c['port']));reply=s.recv(256).decode()
 else:
  if c['dest'].startswith(('224.','239.')):s.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_IF,socket.inet_aton(c['source']))
  target=(c['dest'],c['port'])
  if family==socket.AF_INET6 and c['dest'].startswith('ff'):
   interface=socket.if_nametoindex('external0')
   s.setsockopt(socket.IPPROTO_IPV6,socket.IPV6_MULTICAST_IF,interface)
   target=(c['dest'],c['port'],0,interface)
  s.sendto(b'firewall-sandbox',target);reply=s.recvfrom(256)[0].decode()
 print(json.dumps({'allowed':True,'reply':reply}))
except (TimeoutError,OSError) as e:print(json.dumps({'allowed':False,'reason':type(e).__name__}))
'''



DHCP_BROADCAST = r'''
import json,socket,struct,subprocess
mac=bytes.fromhex(json.loads(subprocess.check_output(['ip','-j','link','show','client0']))[0]['address'].replace(':',''))
body=b'initial-dhcp'
udp=struct.pack('!HHHH',68,67,8+len(body),0)+body
header=struct.pack('!BBHHHBBH4s4s',0x45,0,20+len(udp),1,0,64,17,0,socket.inet_aton('0.0.0.0'),socket.inet_aton('255.255.255.255'))
words=struct.unpack('!10H',header);total=sum(words);total=(total & 65535)+(total >> 16);total=(total & 65535)+(total >> 16)
header=header[:10]+struct.pack('!H',(~total)&65535)+header[12:]
s=socket.socket(socket.AF_PACKET,socket.SOCK_RAW);s.bind(('client0',0));s.send(b'\xff'*6+mac+b'\x08\x00'+header+udp)
'''

def start_server(pid=None, ips=(), interfaces=()):
    command = ['python3', '-u', '-c', SERVER, json.dumps(list(ips)), json.dumps(list(interfaces))]
    if pid: command = ['nsenter', '-t', str(pid), '-n', *command]
    p = subprocess.Popen(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.stdout.readline().strip() != 'ready':
        raise RuntimeError('Test server failed: ' + p.stderr.read())
    return p


def check(pid, source, dest, port, allowed, proto='tcp', reply=None):
    payload = dict(source=source, dest=dest, port=port, proto=proto)
    result = json.loads(inside(pid, 'python3', '-c', PROBE, json.dumps(payload)).stdout)
    if result['allowed'] != allowed or (reply and result.get('reply') != reply):
        raise AssertionError(f'Packet case failed: {payload}, expected {allowed}, got {result}')
    return dict(payload, allowed=allowed)


def test_transition(root,output,policy,artifact):
    """Actual actuator, failed-acceptance guard, independent recovery and commit."""
    context={'host':policy['host'],'pid':os.getpid(),'root':str(root.resolve()),
             'net_inode':os.stat('/proc/self/ns/net').st_ino,
             'mnt_inode':os.stat('/proc/self/ns/mnt').st_ino,'test_timer_seconds':8}
    (root/'sandbox-context.json').write_text(json.dumps(context))
    dest=root/'var/lib/phoenix-firewall';dest.mkdir(mode=0o700,parents=True,exist_ok=True)
    def command(*args):
        return run('chroot',str(root),'python3','/opt/phoenix-firewall/transition.py',*args,'--sandbox')
    def candidate():
        copy=json.loads(json.dumps(artifact))
        result=run('chroot',str(root),'python3','-c',
                   "import sys,json;sys.path.insert(0,'/opt/phoenix-firewall');import collect_current;print(json.dumps(collect_current.collect(json.loads(sys.argv[1]))))",json.dumps(policy))
        live=json.loads(result.stdout)
        copy['baseline']={k:live[k] for k in copy['baseline']}
        (dest/'candidate.json').write_text(json.dumps(copy));(dest/'candidate.json').chmod(0o600)
        return copy
    candidate()
    state=json.loads(command('activate','--maintenance-confirmed','--console-confirmed').stdout)
    snapshot=root/'var/backups/phoenix-firewall'/state['id']
    deadline=time.monotonic()+20
    while not (snapshot/'ROLLED_BACK').exists():
        if time.monotonic()>deadline:raise AssertionError('Full activation did not recover independently')
        time.sleep(.1)
    if not run('chroot',str(root),'ufw','status').stdout.startswith('Status: inactive'):
        raise AssertionError('Actuator recovery did not restore inactive UFW')
    # A new reviewed attempt can be committed; the later timer must then be harmless.
    context['test_timer_seconds']=30
    (root/'sandbox-context.json').write_text(json.dumps(context))
    proposed=candidate()
    state=json.loads(command('activate','--maintenance-confirmed','--console-confirmed').stdout)
    snapshot=root/'var/backups/phoenix-firewall'/state['id']
    refused=subprocess.run(['chroot',str(root),'python3','/opt/phoenix-firewall/transition.py',
                            'commit','--id',state['id'],'--sandbox'],capture_output=True,text=True)
    if refused.returncode==0:raise AssertionError('Commit accepted missing verification receipt')
    receipt={'id':state['id'],'candidate_digest':current.digest(proposed),'checked_at':time.time(),
             'checks':{k:True for k in ('fresh_admin_ssh','private_boundary','dns','storage','internet','monitoring','slurm_smoke','mpi_smoke')}}
    (snapshot/'acceptance.json').write_text(json.dumps(receipt))
    result=json.loads(command('commit','--id',state['id']).stdout)
    if not result['committed']:raise AssertionError('Verified commit failed')
    context['token']=uuid.uuid4().hex;context['snapshot']=state['id'];context['delay_seconds']=2
    (root/'timer-token').write_text(context['token'])
    (root/'timer-request.json').write_text(json.dumps(context))
    deadline=time.monotonic()+15
    while not (root/('timer-completed-'+context['token'])).exists():
        if time.monotonic()>deadline:raise AssertionError('Late committed timer test did not execute')
        time.sleep(.1)
    if not run('chroot',str(root),'ufw','status').stdout.startswith('Status: active'):
        raise AssertionError('A late timer undid a committed policy')


def worker(baseline_path, output):
    baseline = json.loads(baseline_path.read_text()); policy = baseline['policy']
    for namespace in ('net', 'mnt'):
        if os.stat('/proc/self/ns/' + namespace).st_ino == os.stat('/proc/1/ns/' + namespace).st_ino:
            raise RuntimeError('Refuse to run tests in the host ' + namespace + ' namespace')
    run('mount', '--make-rprivate', '/')
    # Hide the host systemd bus and xtables lock from every test command.
    run('mount', '-t', 'tmpfs', 'tmpfs', '/run')
    run('ip', 'link', 'set', 'lo', 'up')
    root = output / 'root'; root.mkdir()
    private_root(root, baseline)
    def ufw(*args): return run('chroot', str(root), '/usr/sbin/ufw', *args)
    def recovery(*args): return run('chroot', str(root), '/usr/bin/python3', '/opt/phoenix-firewall/recovery.py', *args)
    processes = []
    checks = []
    try:
        private = child(); processes.append(private)
        public = child(); processes.append(public)
        host_ip = policy['address']; private_if = policy['private_interface']
        other_ip = '10.0.0.5' if host_ip != '10.0.0.5' else '10.0.0.7'
        link(private.pid, private_if, 'client0', host_ip + '/16', '10.0.1.10/16')
        for ip in ('10.0.0.1', '10.0.0.5', '10.0.0.7', '10.0.0.9'):
            if ip != host_ip: inside(private.pid, 'ip', 'address', 'add', ip + '/32', 'dev', 'client0')
        inside(private.pid, 'ip', 'route', 'add', 'default', 'via', host_ip)
        wan = policy['uplink_interface'] or 'wan-test0'
        public_ip = (policy['uplink_address'] or '140.221.169.190/26').split('/')[0]
        link(public.pid, wan, 'external0', public_ip + '/26', '140.221.169.129/26')
        run('ip', '-6', 'address', 'add', '2001:db8::190/64', 'dev', wan, 'nodad')
        inside(public.pid, 'ip', '-6', 'address', 'add', '2001:db8::129/64', 'dev', 'external0', 'nodad')
        # Seed the captured inactive host rules, including unrelated libvirt chains.
        run('iptables-restore', input=baseline['iptables'])
        run('ip6tables-restore', input=baseline['ip6tables'])
        run('sysctl', '-q', '-w', 'net.ipv4.ip_forward=' + baseline['forwarding'])
        nat_before = run('iptables', '-t', 'nat', '-S').stdout
        libvirt_before = [s for s in run('iptables-save').stdout.splitlines() if 'LIBVIRT' in s]
        snapshot = '/var/backups/phoenix-firewall/initial'
        args = ['capture', snapshot, '--network', policy['private_network'], '--uplink', wan]
        if policy['is_nuc']: args += ['--gateway']
        recovery(*args)
        # Runtime inactivity can coexist with ENABLED=yes. Normalize only the
        # sandbox's working copy, after preserving the exact original for recovery.
        conf = root / 'etc/ufw/ufw.conf'
        conf.write_text(conf.read_text().replace('ENABLED=yes', 'ENABLED=no'))
        defaults_file = root / 'etc/default/ufw'
        defaults_file.write_text(re.sub(r'(?m)^IPT_MODULES=.*$', 'IPT_MODULES=\"\"', defaults_file.read_text()))
        # Remove only the two explicitly reviewed saved NUC allowances in private config.
        for command in baseline['saved_rules']:
            tokens = command.split()[1:]
            if tokens[0] == 'route': tokens.insert(1, 'delete')
            else: tokens.insert(0, 'delete')
            ufw('--force', *tokens)
        for name in ('before.rules', 'before6.rules'):
            p = root / 'etc/ufw' / name
            p.write_text(current.before_rules(p.read_text(), policy))
        for direction, action in policy['defaults'].items(): ufw('default', action, direction)
        ufw('logging', 'off')
        for command in policy['commands']: ufw(*command)
        processes.append(start_server(ips=(host_ip, public_ip), interfaces=(private_if,wan)))
        processes.append(start_server(public.pid))
        processes.append(start_server(private.pid))
        ufw('--force', 'enable')
        if not ufw('status').stdout.startswith('Status: active'): raise AssertionError('Sandbox UFW did not activate')
        # All tested listeners were started before activation; probes use fresh sockets.
        if policy['is_nuc']:
            for port, proto in [(22,'tcp'),(53,'tcp'),(53,'udp'),(67,'udp'),(123,'udp')]:
                checks.append(check(private.pid, '10.0.1.10', host_ip, port, True, proto))
            for port in (111,2049,3000,6817,6819,9100,9835,50000):
                subnet_nfs = port == 2049 and any(
                    r[:3] == ['allow', 'in', 'on'] and '2049' in r and '10.0.0.0/16' in r
                    for r in policy['commands'])
                checks.append(check(private.pid, '10.0.1.10', host_ip, port, subnet_nfs))
            for port in (22,6817,6819,50000):
                checks.append(check(private.pid, other_ip, host_ip, port, True))
            checks.append(check(private.pid, other_ip, host_ip, 50001, True, 'udp'))
            checks.append(check(private.pid, '10.0.1.10', '140.221.169.129', 4443, True, reply=public_ip))
            checks.append(check(private.pid, '10.0.1.10', '140.221.169.129', 53, True, 'udp'))
        else:
            for port in (22,6818,9100,9835):
                checks.append(check(private.pid, '10.0.0.1', host_ip, port, True))
            for port in (22,6818,50000): checks.append(check(private.pid, other_ip, host_ip, port, True))
            for port in (9100,9835): checks.append(check(private.pid, other_ip, host_ip, port, False))
            checks.append(check(private.pid, other_ip, host_ip, 50001, True, 'udp'))
            for port in (22,111,2049,6818,9100,9835,50000):
                checks.append(check(private.pid, '10.0.1.10', host_ip, port, False))
            if policy['host'] == 'cxl09': checks.append(check(private.pid, '10.0.0.1', host_ip, 111, True))
        for port in (22,111,2049,3000,6817,6818,6819,9100,9835,50000):
            checks.append(check(public.pid, '140.221.169.129', public_ip, port, False))
        for port in (22,6817,9100):
            checks.append(check(public.pid, '2001:db8::129', '2001:db8::190', port, False))
        if policy['is_nuc']:
            for dest, port in [('224.0.0.251',5353),('239.255.255.250',1900)]:
                checks.append(check(public.pid, '140.221.169.129', dest, port, False, 'udp'))
                checks.append(check(private.pid, '10.0.1.10', dest, port, True, 'udp'))
            for dest,port in [('ff02::fb',5353),('ff02::f',1900)]:
                checks.append(check(public.pid, '2001:db8::129', dest, port, False, 'udp'))
            checks.append(check(os.getpid(), public_ip, '140.221.169.129', 5353, False, 'udp'))
            checks.append(check(os.getpid(), '2001:db8::190', '2001:db8::129', 5353, False, 'udp'))
            # Initial DHCP clients have no address yet: verify the acceptance
            # counter using an actual Ethernet broadcast with source 0.0.0.0.
            def dhcp_count():
                return sum(int(line.split()[0]) for chain in ('ufw-before-input','ufw-user-input') for line in run('iptables','-n','-v','-x','-L',chain).stdout.splitlines() if 'dpt:67' in line)
            run('sysctl','-q','-w','net.ipv4.conf.all.rp_filter=0','net.ipv4.conf.'+private_if+'.rp_filter=0')
            previous=dhcp_count()
            inside(private.pid,'python3','-c',DHCP_BROADCAST)
            time.sleep(.1)
            if dhcp_count() != previous+1: raise AssertionError('Initial source-zero DHCP counter mismatch: '+str(previous)+' -> '+str(dhcp_count())+'\n'+run('iptables','-n','-v','-x','-L','ufw-user-input').stdout)
            checks.append({'source':'0.0.0.0','dest':'255.255.255.255','port':67,'proto':'udp','allowed':True})
        # Exact trusted sources arriving on the wrong interface must still fail.
        spoof = other_ip if policy['is_nuc'] else '10.0.0.1'
        inside(public.pid,'ip','address','add',spoof+'/32','dev','external0')
        inside(public.pid,'ip','route','add',policy['private_network'],'via',public_ip)
        run('sysctl','-q','-w','net.ipv4.conf.all.rp_filter=0','net.ipv4.conf.'+wan+'.rp_filter=0')
        checks.append(check(public.pid,spoof,host_ip,6817 if policy['is_nuc'] else 22,False))
        if policy['is_nuc']:
            # A real listener exists behind the router: a timeout must come from
            # filtering rather than the absence of a destination service.
            forward_target=next(ip for ip in ('10.0.0.5','10.0.0.7','10.0.0.9') if ip!=other_ip)
            route=inside(public.pid,'ip','route','get',forward_target).stdout
            if route.startswith('local '):raise AssertionError('Forwarding target is accidentally local to the attacker fixture')
            checks.append(check(public.pid,'140.221.169.129',forward_target,22,False))
        # Repeated enable/reload/disable must neither duplicate NAT nor erase libvirt.
        for action in ('reload', 'disable', 'enable'):
            ufw('--force', action)
            if run('iptables', '-t', 'nat', '-S').stdout != nat_before: raise AssertionError('NAT changed during ' + action)
            after = [s for s in run('iptables-save').stdout.splitlines() if 'LIBVIRT' in s]
            if after != libvirt_before: raise AssertionError('Libvirt rules changed during ' + action)
        artifact = {'source_sha256':current.source_manifest(),
                    'baseline':{k:baseline[k] for k in ('fingerprint','rules_fingerprint','forwarding','boot_enabled')},'policy': policy, 'files': {f: (root/'etc/ufw'/f).read_text() for f in current.FILES},
                    'defaults': (root/'etc/default/ufw').read_text(), 'saved_rules': ufw('show','added').stdout}
        original_modules = re.search(r'(?m)^IPT_MODULES=.*$', baseline['defaults'])
        if original_modules:
            artifact['defaults'] = re.sub(r'(?m)^IPT_MODULES=.*$', lambda m: original_modules[0], artifact['defaults'])
        # An artifact must not enable the host at boot merely by being staged/copied.
        artifact['files']['ufw.conf'] = artifact['files']['ufw.conf'].replace('ENABLED=yes','ENABLED=no')
        # Inject a partial-rollout failure only in the sandbox, then require the
        # independent timer to restore both forwarding and dependent sysctls.
        run('sysctl','-q','-w','net.ipv4.ip_forward='+('0' if baseline['forwarding']=='1' else '1'))
        opposite='disable' if baseline['boot_enabled']=='enabled' else 'enable'
        run('chroot',str(root),'systemctl','--no-reload',opposite,'ufw')
        token=uuid.uuid4().hex
        (root/'timer-token').write_text(token)
        request={'pid':os.getpid(),'net_inode':os.stat('/proc/self/ns/net').st_ino,
                 'mnt_inode':os.stat('/proc/self/ns/mnt').st_ino,'root':str(root.resolve()),'token':token}
        (output/'timer-request.json').write_text(json.dumps(request))
        deadline=time.monotonic()+30
        while not (root/snapshot.lstrip('/')/'ROLLED_BACK').exists():
            if time.monotonic()>deadline:raise AssertionError('Independent systemd test timer did not recover the isolated firewall')
            time.sleep(.1)
        if run('iptables', '-t', 'nat', '-S').stdout != nat_before: raise AssertionError('Recovery changed NAT')
        for f in current.FILES:
            if (root/'etc/ufw'/f).read_text() != baseline['files'][f]: raise AssertionError('Recovery did not restore ' + f)
        if (root/'etc/default/ufw').read_text()!=baseline['defaults']:raise AssertionError('Recovery did not restore defaults')
        restored=json.loads((root/snapshot.lstrip('/')/'state.json').read_text())
        for key,value in restored['sysctls'].items():
            if run('sysctl','-n',key).stdout.strip()!=value:raise AssertionError('Recovery did not restore '+key)
        committed=root/'var/backups/phoenix-firewall/committed'
        committed.mkdir();(committed/'COMMITTED').touch()
        recovery('rollback','/var/backups/phoenix-firewall/committed')
        restored_boot=subprocess.run(['chroot',str(root),'systemctl','is-enabled','ufw'],capture_output=True,text=True).stdout.strip()
        if restored_boot!=baseline['boot_enabled']:raise AssertionError('Original UFW boot policy was not restored')
        # Newly allowed connections after recovery prove the rollback actually opened UFW.
        checks.append(check(public.pid, '140.221.169.129', public_ip, 22, True))
        checks.append(check(private.pid, '10.0.1.10', host_ip, 22, True))
        if policy['is_nuc']:
            checks.append(check(private.pid, '10.0.1.10', '140.221.169.129', 4443, True, reply=public_ip))
            checks.append(check(public.pid,'140.221.169.129',forward_target,22,True))
        artifact['tests'] = {'packet_cases': checks, 'nat_preserved': True, 'libvirt_preserved': True,
                             'enable_reload_disable': 'passed', 'rollback_logic': 'passed', 'partial_failure_forwarding_restore':'passed',
                             'systemd_timer_execution': 'passed in pinned isolated namespaces', 'timer_units_syntax':'passed',
                             'boot_restore':'passed','transition_lifecycle':'isolated-test-in-progress','production_activation': False}
        test_transition(root,output,policy,artifact)
        artifact['tests']['transition_lifecycle']='passed'
        (output/'candidate.json').write_text(json.dumps(artifact, indent=2))
        print(json.dumps({'host': policy['host'], 'packet_cases': len(checks), 'recovery': 'passed'}), flush=True)
    finally:
        for p in reversed(processes):
            if p.poll() is None: p.terminate()
        for p in reversed(processes):
            try: p.wait(timeout=3)
            except subprocess.TimeoutExpired: p.kill(); p.wait()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('baseline', type=Path); p.add_argument('output', type=Path)
    p.add_argument('--worker', action='store_true')
    a = p.parse_args()
    if os.geteuid() != 0: raise SystemExit('Root is needed for isolated namespaces')
    if a.worker: worker(a.baseline, a.output); return
    a.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    command=['unshare','--mount','--net','--fork','python3',str(Path(__file__).resolve()),
             str(a.baseline.resolve()),str(a.output.resolve()),'--worker']
    process=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    timers=[];seen=set()
    deadline=time.monotonic()+180
    try:
        while process.poll() is None:
            for request in (a.output/'timer-request.json',a.output/'root/timer-request.json'):
                if not request.exists():continue
                try:data=json.loads(request.read_text())
                except json.JSONDecodeError:continue
                if data['token'] in seen:continue
                if Path(data['root']).resolve()!=(a.output/'root').resolve():raise ValueError('Wrong sandbox root')
                delay=int(data.get('delay_seconds',2))
                if not 2<=delay<=60:raise ValueError('Invalid isolated timer delay')
                timer='phoenix-firewall-sandbox-'+uuid.uuid4().hex
                run('systemd-run','--quiet','--collect','--unit='+timer,'--on-active='+str(delay)+'s',
                    '--timer-property=AccuracySec=100ms','/usr/bin/python3',
                    str(Path(__file__).with_name('timer_entry.py').resolve()),str(data['pid']),
                    str(data['net_inode']),str(data['mnt_inode']),data['root'],data['token'],
                    '--snapshot',data.get('snapshot','initial'))
                timers.append(timer);seen.add(data['token'])
                (a.output/'root'/('timer-armed-'+data['token'])).touch()
            if time.monotonic()>deadline:raise TimeoutError('Sandbox timed out')
            time.sleep(.1)
        stdout,stderr=process.communicate(timeout=3)
    finally:
        for timer in timers:
            subprocess.run(['systemctl','stop',timer+'.timer',timer+'.service'],capture_output=True,timeout=15)
            subprocess.run(['systemctl','reset-failed',timer+'.timer',timer+'.service'],capture_output=True,timeout=15)
        if process.poll() is None:process.kill();process.wait()
    # All mounts disappear with the private worker; deleting the scratch tree cannot
    # traverse mounted host /usr after that worker exits.
    if (a.output / 'root').exists(): shutil.rmtree(a.output / 'root', ignore_errors=False)
    if process.returncode:
        print(stderr, file=sys.stderr); raise SystemExit(process.returncode)
    print(stdout, end='')


if __name__ == '__main__': main()
