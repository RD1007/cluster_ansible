# datadog_monitors

Monitors and dashboards as plain data (`vars/monitors.yml`,
`vars/dashboards.yml`), applied with `ansible.builtin.uri` — not clicked
together in the UI, so the whole set is reviewable in a diff and
reproducible in a fresh org.

**Never touches the API by default — two independent gates, not one:**

1. `ansible_check_mode` — with `--check`, every payload renders via
   `debug`/`to_nice_json` and nothing else runs, regardless of
   `dd_manage_monitors`.
2. `dd_manage_monitors: true` — the actual `GET`/`POST`/`PUT` tasks
   additionally require this. Default `false` (`group_vars/all/datadog.yml`).

**Idempotent by searching first, then choosing PUT-vs-POST**: monitors
search by the `managed_by:ansible` tag (Datadog's monitor search supports
that query); dashboards list everything and match by title client-side in
Jinja instead — less certain the Dashboards API supports the same
tag-filtered search, so this doesn't depend on it. Either way, a name/title
already in the account gets `PUT` to its existing ID; anything new gets
`POST`. Verified the name→id lookup and PUT-vs-POST URL construction
against synthetic fake API responses (never a real call — this repo never
calls the Datadog API, full stop) before trusting either task file.

**`make booth`** applies both dashboards (idempotently, same as
`make dd-monitors`) and prints the booth dashboard's URL — Ansible can't
control which browser on which machine actually displays it on the venue's
back wall, so printing the URL for a student to open there is as far as
automation goes.

## Known limit

Metric names in both files (`gpu.*`, `snmp.geist.rpdu.load.total`,
`slurm.jobs.*`) follow documented conventions but aren't verified against
a live agent — no hardware or real Datadog org this session. Confirm
against the Metrics Explorer once real telemetry is flowing, before
trusting these to actually fire.

## Usage

```bash
make dd-monitors   # opt-in — requires dd_manage_monitors: true
make booth          # applies dashboards + prints the booth URL
ansible-playbook playbooks/dd_monitors.yml --check --diff   # renders every payload, calls nothing
```
