# cache_sources

`make cache-sources` — pre-downloads every tarball to `/apps/cache` (so
competition-week builds never depend on the venue's one shared, contended
1 GbE uplink) and writes the computed sha256 back into
`group_vars/all/versions.yml`, so provenance is generated once and checked
into git, not hand-maintained and inevitably wrong.

**Skips anything that already has a checksum** — re-running this is a
no-op for components already cached, which is also what makes the
round-trip check in `docs/07-applications.md` meaningful (run twice, second
run changes nothing).

**Only handles `{version, url, sha256}` entries with a real URL.**
`gcc`/`spack`'s `{git, commit}` entries are not resolved here — tag/branch
naming isn't standardized enough across projects to guess generically
(gcc's own `releases/gcc-13.4.0` is a *tag*, not the `releases/gcc-13`
*branch* the version number would suggest — confirmed with
`git ls-remote`, not assumed). `aocc`/`aocl`, whose `url` is still the
literal string `"TBD"`, are excluded the same way — caught by testing the
actual filter chain against real `versions.yml` data, not just against one
entry in isolation: a naive `selectattr('value.url', 'defined')` matches
`url: "TBD"` too, since the *key* is defined even when the value isn't a
real URL. Resolve git-shaped entries by hand:

```bash
git ls-remote --tags <repo-url> '*<version>*'   # find the tag
# use the peeled (^{}) SHA — the commit the tag points to, not the tag object
```

**Writes to `versions.yml` via a scoped multi-line regex
(`ansible.builtin.replace`), delegated to `localhost`**, not a full
YAML-parse-and-rewrite — that would lose every comment in the file.
Validated against a scratch copy before ever pointing this at the real
file: the regex anchors on the specific component's name, so it can only
ever touch that one entry's `sha256:` line.

## Usage

```bash
make cache-sources
```
