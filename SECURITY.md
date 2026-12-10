# Security policy

## Supported versions

| version | supported |
|---|---|
| 0.1.x (alpha) | ✔ |

## Reporting a vulnerability

Please **do not open a public issue** for security problems.

Report privately through GitHub's "Report a vulnerability" button (Security tab → Advisories) on
`gausstang/vRSI`. Include the affected version, the platform, a minimal reproduction (use `vrsi demo` data, never real
stores, keys or payloads) and the impact you expect.

We aim to acknowledge reports within 7 days and to publish a fix and advisory within 90 days, sooner for actively
exploited issues. We will credit you unless you prefer otherwise.

## Release key

Packages are checked against a manifest signed with the release key ([docs/verify-package.md](docs/verify-package.md)).
Public key: [`vrsi-release.pub`](vrsi-release.pub). Fingerprint:
`4449af003f0f7f98c7f6f4bbbef00b3af26e458f3fbaaf4cb46211237764217a`. A change of this key is announced here and in the changelog.

## Scope

In scope: anything that lets data leave the machine, lets a non-loopback client or another web page read the dashboard,
lets a modified log pass `vrsi verify` (or pass with anchors in zero-trust mode), weakens encryption, leaks raw content or
keys into the log or exports, or lets reuse mode reveal holdout results beyond the declared budget.

Out of scope: attacks that require the user's own account or root, or both the store and the anchor key, and the
security of the user's own RSI loop, models and evaluators. See [docs/security.md](docs/security.md) for the threat model.

## Design commitments

* No telemetry. Nothing is sent unless you start `vrsi-center uplink`, and then only the metrics table (numbers) to the
  centre node you name, over TLS 1.3 with pinned certificates.
* Loopback-only store dashboard with login and Host check by default; the only way to disable them is the explicitly named
  `--insecure-debug-no-auth` flag, which prints a warning.
* Core has no third-party runtime dependencies; the npm package has no dependencies and no install scripts.
* Releases are planned to use PyPI Trusted Publishing and npm provenance, with an SBOM attached.
* Every change has a record with file hashes, check results and a review ([docs/engineering.md](docs/engineering.md)).
  A release comes with a signed manifest, and customers can check packages and an installed copy against it with one
  dependency-free file ([docs/verify-package.md](docs/verify-package.md)).
