# Contributing

Install Python 3.11 or later and uv. From the repository root, run the complete local check with

```sh
./check.sh
```

It checks formatting, lint, types, documentation, examples, the installed distribution and local HTTP behavior. All requests made by the tests use an ephemeral loopback server. Public checkouts run the Python tests and print a final notice about the separately maintained conformance fixtures.

## Maintainer verification

Before merging, run the same command with the fixture checkout and its corresponding lock file. Supply both paths through the environment.

```sh
CONFORMANCE_DIR=/path/to/contract CONFORMANCE_LOCK=/path/to/lock.json ./check.sh
```

The runner checks the selected revision, exercises every local scenario, and tests its own failure reporting. A negative case must fail at the expected location.

## Releasing

The initial version `0.0.0` is a development placeholder. Choose the release version in `pyproject.toml`, give `_VERSION` in `src/ecourier/_transport.py` the same one, and refresh `uv.lock` with `uv lock`. A test fails while the two versions differ. In `CHANGELOG.md`, give what is under `Unreleased` the heading of the version and the date, as `## 1.2.0 - 2026-12-03`, and leave an empty `Unreleased` above it. Run the complete command with the fixtures on every supported Python available to you. Configure the repository's `pypi` environment and the matching trusted publisher on PyPI. The release manager creates the matching `v<version>` tag. The release notes have that section of the changelog, and name the contract commit and the platform release from the lock file, as the API the SDK was built against. There is no release while the lock file has no platform release.

The workflows pin each action to a commit and uv to a version. Dependabot proposes newer actions and dependencies every week. The uv version is in both workflows, and is raised by hand.

The tag workflow repeats the public checks on Python 3.11 through 3.15 on Linux, and on the oldest and newest of them on macOS and Windows, validates the tag against the distribution version, builds the source distribution and wheel, and publishes them using trusted publishing.
