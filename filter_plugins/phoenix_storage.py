"""Reject silently reopening a previously private shared directory."""

def directory_policy_safe(existing, requested):
    if not existing.get('exists'):
        return True
    old_other = int(existing['mode'], 8) & 7
    new_other = int(str(requested['mode']), 8) & 7
    if old_other in (0, 1):
        if new_other & ~old_other:
            raise ValueError('Refusing to reopen private directory: ' + requested['path'])
        if requested.get('group') and existing.get('gr_name') != requested['group']:
            raise ValueError('Review changing private directory group: ' + requested['path'])
    return True


class FilterModule:
    def filters(self):
        return {'phoenix_directory_policy_safe': directory_policy_safe}
