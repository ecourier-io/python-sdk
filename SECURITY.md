# Security

## Reporting a vulnerability

Do not open a public issue or a pull request for a security problem in this SDK. Report it privately on GitHub, with [Report a vulnerability](https://github.com/utecca/ecourier-python-sdk/security/advisories/new) on the Security tab of this repository. Only the maintainers can read the report.

A report is easiest to act on when it has:

- The version of the SDK and of Python.
- What happens, and what you expected to happen.
- The smallest code that shows it. Code that runs against a local server is best.

Leave out API keys, webhook secrets, and real documents. If a key or a secret of yours may have been exposed, replace it in eCourier before you report.

We confirm that we have your report, and tell you what we find. Please give us time to release a fix before you make the problem public.

## Supported versions

Security fixes are made in the latest released version. Upgrade to it before you report, where you can. A release that fixes a security problem says so in its notes, under [Releases](https://github.com/utecca/ecourier-python-sdk/releases).

## What this covers

This policy covers the code in this repository and the package that is built from it: how the SDK handles the API key and the webhook secret, where it sends requests, and how it verifies the signature of a webhook.

If the problem is in the eCourier API and not in this SDK, report it the same way. We pass it on.
