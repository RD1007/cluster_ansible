# preflight

The first thing that runs against a node, and the only role every other role's
playbook should depend on transitively. Fails fast, before anything mutates a
node, on:

1. Any `.env` var with no safe default (`HEAD_NODE`, `COMPUTE_NODES`,
   `SLURM_DB_PASSWORD`, `PDU_HOST`, `DD_API_KEY`, `DD_APP_KEY` — see
   `defaults/main.yml`) that resolves empty. Named individually in the
   failure message, not "some var is missing."
2. `SSH_KEY` pointing at a path that doesn't exist on the control machine.
3. Basic SSH reachability to every host in the play.

Checks 1 and 2 run `delegate_to: localhost` + `run_once: true` — they are
pure control-node checks and must be able to fail with zero network
connectivity to any node. Everything else (vars with a sensible fallback,
like `fabric_mode` or `power_budget_watts`) is allowed to default quietly at
the `group_vars` layer; this role only guards the vars where a fake default
would be actively misleading. The final debug task prints every value —
defaulted or not — so nothing is opaque before `make site` continues.

## Usage

```bash
make ping          # this role only
make site          # runs first, as part of bootstrap
```

**Negative test:** point `ENV_FILE` at an empty file (or just don't create
`.env`) and run `make ping` — it must fail naming each missing variable, not
half-configure anything.
