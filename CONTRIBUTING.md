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

A maintainer makes a release by publishing a release on GitHub. That starts the workflow that publishes the package to PyPI.

1. Check the lock file. It names the reviewed commit of the fixtures, and the platform release the SDK was built against. There is no release while it has no platform release.
2. Run the command under "Maintainer verification" on every supported Python available to you. Nothing on GitHub runs the fixtures.
3. On GitHub, draft a release with the new tag `v<version>`, such as `v1.2.0`, or `v1.2.0rc1` for a pre-release. Its notes say what changes for a caller. They also name the contract commit and the platform release from the lock file, as the API the SDK was built against, and say that the footer of the eCourier portal shows the release that is running. Then publish the release.

The workflow `publish.yml` runs when the release is published. It repeats the public checks on Python 3.11 through 3.15 on Linux, and on the oldest and newest of them on macOS and Windows. It takes the version from the tag, writes it into the package, builds the source distribution and the wheel, and publishes them with trusted publishing.

The version is not set in the repository. `pyproject.toml`, `_VERSION` in `src/ecourier/_transport.py` and `uv.lock` hold the placeholder `0.0.0`, before a release and after it, and a test fails while the first two differ. The workflow writes the version of the release into the package it publishes, and commits nothing.

There is no changelog file: the notes of the releases are the changelog.

The workflow needs one thing set up once: the repository's `pypi` environment, and on PyPI a trusted publisher for this repository, the workflow `publish.yml` and that environment. It holds no secret.

The workflows pin each action to a commit and uv to a version. Dependabot proposes newer actions and dependencies every week. The uv version is in both workflows, and is raised by hand.
