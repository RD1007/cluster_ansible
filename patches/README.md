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

- `gcc-13.4-glibc-termio.patch`: upstream GCC commit
  `d32ece49d32b00448d967e7dbc6900fb25cbc775`, backported to the pinned
  GCC 13.4.0 checkout. Removes obsolete termio ioctl interceptors from
  libsanitizer so it builds with glibc 2.42 and newer (Ubuntu 26.04 uses
  glibc 2.43 on the tested node). Preserves sanitizer support.
  [Upstream commit](https://github.com/gcc-mirror/gcc/commit/d32ece49d32b00448d967e7dbc6900fb25cbc775).
  The role applies it during gcc-prepare; make manifest lists it for provenance.
