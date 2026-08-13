# patches/

Team modifications to third-party sources — SC26 requires patches be
submitted to the judges two weeks before competition, so "what did we
change and why" has to be reviewable on its own, not buried in a role's
`tasks/`.

## Convention

One `.patch` file per modification, named `<component>-<short-description>.patch`
(e.g. `mfc-scc26-gpu-arch.patch`), generated with `git diff` /
`diff -u` against the pinned upstream commit/version
(`group_vars/all/versions.yml`) — never against a moving branch, for the
same reason nothing else in this repo pins to one.

**The index is generated, not hand-maintained** — `make manifest`
(`playbooks/manifest.yml`) lists every `*.patch` file found here in
`MANIFEST.md`'s own provenance table, the same way it lists every pinned
software version. Add a patch file; the next `make manifest` run picks it
up. Nothing to update by hand.

## Current state

Empty — no third-party source needed modification while building this
repo. That's expected for foundation work with no hardware to build
against yet; it's exactly the kind of thing that changes once real builds
start.
