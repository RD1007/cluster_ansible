"""Read-only shared-mount availability check; never touches files on NFS."""

from pathlib import Path
from datadog_checks.base import AgentCheck


class ClusterMounts(AgentCheck):
    def check(self, instance):
        mounts = set()
        for line in Path('/proc/self/mountinfo').read_text().splitlines():
            fields = line.split()
            mounts.add(fields[4].replace('\\040', ' '))
        for path in instance.get('paths', ['/projects', '/shared/home']):
            mounted = path in mounts
            self.service_check(
                'cluster.shared_mount', self.OK if mounted else self.CRITICAL,
                tags=['mountpoint:' + path],
                message='Shared path is mounted' if mounted else 'Shared mount is missing',
            )
