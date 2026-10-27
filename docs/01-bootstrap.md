# 01 — Bootstrap

`make bootstrap` = `roles/preflight` + `roles/common`. This is the first
thing that touches a node, and every other `make` target depends on it
transitively.

1. **`roles/preflight`** fails fast, before anything mutates a node, on
   any `.env` var with no safe default (named individually — see its
   `README.md`), a missing `SSH_KEY` file, or basic SSH unreachability.
   All of this runs `delegate_to: localhost` where it can, so a totally
   unreachable cluster still fails on the *first* thing wrong with it
   instead of a connection timeout masking a bad `.env`.
2. **`roles/common`** — Ubuntu universe/multiverse, build-essential and development packages (needed to
   bootstrap GCC later, `roles/gcc_openmpi`), chrony, and a starting-point
   sysctl profile for network buffers and swappiness.

## Getting from zero to a running `make ping`

```bash
make deps                # ansible-galaxy install -r requirements.yml
cp .env.example .env      # fill in real values — see 02-secrets-and-env.md
make check                 # lint + syntax-check + inventory graph, no network
make ping                  # this is where preflight actually runs
```

**Negative test worth running once**: point at an empty or missing `.env`
and run `make ping` — it must name every missing variable individually and
stop before attempting any SSH connection at all. See
`roles/preflight/README.md` for exactly what that looks like.
