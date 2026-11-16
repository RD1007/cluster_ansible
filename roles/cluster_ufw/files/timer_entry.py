#!/usr/bin/env python3
"""Dispatch a transient recovery test ONLY into the pinned isolated namespaces."""
import argparse
import os
import re
from pathlib import Path
import subprocess


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('pid',type=int);p.add_argument('net_inode',type=int);p.add_argument('mnt_inode',type=int)
    p.add_argument('root',type=Path);p.add_argument('token')
    p.add_argument('--snapshot',default='initial')
    a=p.parse_args()
    if not re.fullmatch(r'(initial|[0-9a-f]{32})',a.snapshot):raise SystemExit('Invalid test snapshot')
    root=a.root.resolve()
    if not str(root).startswith('/var/tmp/phoenix-firewall-sandbox-') or root.name!='root':
        raise SystemExit('Not a private test root')
    if (root/'timer-token').read_text()!=a.token:raise SystemExit('Wrong test token')
    if (root/'run/systemd/private').exists():raise SystemExit('Host systemd bus must not be exposed')
    descriptors=[]
    try:
        for name,expected in [('net',a.net_inode),('mnt',a.mnt_inode)]:
            descriptor=os.open(f'/proc/{a.pid}/ns/{name}',os.O_RDONLY)
            descriptors.append(descriptor)
            if os.fstat(descriptor).st_ino!=expected or expected==os.stat('/proc/1/ns/'+name).st_ino:
                raise SystemExit('Namespace changed or matches production; aborting')
        # Open descriptors pin the verified namespaces even if a PID exits/reuses.
        subprocess.run(['nsenter','--net=/proc/self/fd/'+str(descriptors[0]),
                        '--mount=/proc/self/fd/'+str(descriptors[1]),'--',
                        'chroot',str(root),'/usr/bin/python3','/var/backups/phoenix-firewall/'+a.snapshot+'/recovery.py',
                        'rollback','/var/backups/phoenix-firewall/'+a.snapshot],
                       check=True,pass_fds=descriptors,timeout=30)
        (root/('timer-completed-'+a.token)).write_text('Isolated recovery invocation completed\n')
    finally:
        for descriptor in descriptors:os.close(descriptor)


if __name__=='__main__':main()
