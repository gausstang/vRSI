# Releasing (maintainers)

**English** · [简体中文](zh-CN/releasing.md) · [日本語](ja/releasing.md) · [한국어](ko/releasing.md) · [Español](es/releasing.md) · [Deutsch](de/releasing.md) · [Français](fr/releasing.md)

> **Nothing is published automatically.** Publishing to PyPI or npm makes the code public and cannot be undone (a PyPI
> version number can never be reused). Every release needs an explicit decision by the maintainer.

## Checklist

1. All CI jobs green on `main`; the manual edge-device checks in [test-environment.md](test-environment.md) done.
2. `scripts/test-matrix.sh` passes locally; `python scripts/make_conformance.py && git diff --exit-code conformance/`.
3. Bump the version in `src/vrsi/_version.py`, `npm/package.json` **and** `packages/vrsi-center` (`_version.py` and the
   `vrsi==` line of its `pyproject.toml`); all must match (npm writes a pre-release its own way: Python's `0.1.0a1` is
   `0.1.0-alpha.1` in `npm/package.json`; a test and the Release workflow check it); move "Unreleased" in
   `CHANGELOG.md` to the new version with the date. Bring the documentation in Japanese, Korean, Spanish, German
   and French up to date with the English pages (between releases only English and Simplified Chinese are kept
   current, see [engineering.md](engineering.md)); code blocks stay identical in all languages. Put the new version and date on the product card
   ([spec-card.md](spec-card.md)) and measure its numbers again (`python tools/audit/footprint.py`). Put the new
   version in the two places of `src/vrsi/skill/navigator.md` that name it (a test checks both).
4. Build and check:
   ```bash
   python -m build && python -m build --outdir dist packages/vrsi-center && python -m twine check dist/*
   (cd npm && npm pack --dry-run)
   ```
5. Tag: `git tag -s v0.1.0a1 -m "vRSI 0.1.0a1" && git push origin v0.1.0a1`.
6. Run the **Release** workflow manually (Actions → Release → Run workflow) with the tag. It builds the sdist, wheel and
   npm tarball, produces an SBOM and checksums, and uploads them as workflow artifacts. The publish jobs run only when
   the `publish` input is `true` **and** a maintainer approves the protected `pypi` / `npm` environment.

## One-time setup (when the maintainer decides to publish)

* **PyPI**: create the project with a [Trusted Publisher](https://docs.pypi.org/trusted-publishers/) for
  `gausstang/vRSI`, workflow `release.yml`, environment `pypi`. No API token is stored in GitHub. There are two
  projects, `vrsi` and `vrsi-center`; each needs its publisher. The four values (owner, repository, workflow,
  environment) must be the same in both, letter for letter: the workflow uploads both projects with one token, and
  PyPI issues a token for both only when their publishers are identical. A "pending" publisher (for a project that
  does not exist yet) creates only one project per run, so the first release needs one run per project: after the
  first run has failed on the upload, run the failed job again. Nothing is uploaded by a failed run. (Experience of
  the 0.1.0a1 release: "Non-user identities cannot create new projects" on the first run, "OIDC scoped token is not
  valid for project" while the two publishers differed.)
* **npm**: configure npm trusted publishing for the package `@vrsi/vrsi` with the same repository and workflow, or add an
  automation token as the `NPM_TOKEN` secret of the `npm` environment. Publishing uses `--provenance`.
* In repository settings, create environments `pypi` and `npm` with "Required reviewers" set to the maintainer.
* Try TestPyPI first (`repository-url: https://test.pypi.org/legacy/`).

Note that npm provenance and PyPI attestations require the source repository to be public at publish time; decide on the
repository's visibility before the first release.

## Change audit, manifest and signature

Customers check packages against a signed manifest ([verify-package.md](verify-package.md)).

* Before building: `python tools/change_audit/change_audit.py check --release` must pass ([engineering.md](engineering.md)).
* After building: `python tools/release/make_release.py manifest dist` writes `dist/vrsi-<version>.manifest.json`. The Release workflow does the same.
* On the maintainer's own machine: `python tools/release/make_release.py sign dist/vrsi-<version>.manifest.json vrsi-release.key` writes the `.sig` file. It refuses when the manifest reports change-audit
  problems. Hand out the manifest and the `.sig` file with the packages.
* Once: `python tools/release/make_release.py keygen vrsi-release.key vrsi-release.pub` creates the release key (needs `vrsi[crypto]`). Keep `vrsi-release.key` and its passphrase offline,
  with a backup, never in the repository and never in CI. Publish `vrsi-release.pub` and its fingerprint in at
  least two places. A lost or leaked key means a new key and telling every customer.
