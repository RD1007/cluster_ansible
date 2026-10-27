# apptainer

Downloads the pinned upstream amd64 .deb release from versions.yml and
installs it with apt, including dependencies. A configured SHA256 is
verified; use make cache-sources to record missing hashes before freeze.
The optional setuid package is not installed.
