# Security policy

## Supported versions

Security fixes are made in the latest released version. Upgrade to it before reporting a problem you found in an earlier one.

## Reporting a vulnerability

Report a suspected vulnerability privately, through [Report a vulnerability](https://github.com/utecca/ecourier-python-sdk/security/advisories/new) on this repository's Security tab. Do not open a public issue or pull request for it.

Say which version of the package, of Python and of HTTPX you use, what you expected and what happened, and how to reproduce it. A short script against a local server is the most useful form.

Leave out API keys, webhook secrets and customer documents. If a key or a secret may have been exposed, replace it in eCourier first, then report.

We confirm a report, tell you what we found, and credit you in the release notes of the fix unless you ask us not to.

## Scope

This policy covers the code in this repository: how the client handles the API key and the webhook secret, where it sends requests, and how it verifies webhook signatures. A problem in the eCourier API or platform itself is outside this repository. Report it to eCourier support.
