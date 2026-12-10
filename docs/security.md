# Security model and zero trust

**English** · [简体中文](zh-CN/security.md) · [日本語](ja/security.md) · [한국어](ko/security.md) · [Español](es/security.md) · [Deutsch](de/security.md) · [Français](fr/security.md)

[Report a vulnerability](../SECURITY.md) · [GDPR](gdpr.md) · [Data format](data-format.md)

vRSI is a local library. It has **no network client code at all**: no telemetry, no update check, no remote logging, no
"phone home". The only socket it ever opens is the optional dashboard, and that one only on loopback.

## 1. Two layers

| | baseline | zero-trust strict mode |
|---|---|---|
| default | **always on**, cannot be switched off | **off**, so day-to-day debugging is not slowed down |
| how to enable | | `Recorder(..., zero_trust=True)`, `vrsi --zero-trust <cmd>`, or `VRSI_ZERO_TRUST=1` |
| network | the store dashboard binds `127.0.0.1` / `::1` only. Two parts use the network, both in the separately installed package `vrsi-center`, both off until you start them and both TLS 1.3 only: `vrsi-center uplink` sends the metrics table to the centre you name, `vrsi-center serve` receives tables and serves its page ([Centre node](center.md)) | same |
| telemetry | none | none |
| effect on the RSI loop | observe mode (read-only) by default; reuse mode is opt-in per feature | same |
| dashboard access | login with user name and password (scrypt hash on disk; initial login `admin` / `admin`, with a warning until it is changed) → HttpOnly `SameSite=Strict` session cookie, 8 h; `Host` must be a loopback name (blocks DNS rebinding); data routes GET/HEAD only, POST only for the login forms and only from the page itself; strict CSP; no external resources | + dashboard locks after 10 failed logins |
| integrity | hash chain + checkpoints, checked by `vrsi verify` on demand | + the writer verifies the whole store before appending; reuse queries and the dashboard re-verify whenever the log changed and **fail closed** |
| validation | on write | + every record re-validated on read |
| tamper resistance against an attacker who can rewrite the whole store | not covered (a consistent rewrite of all segments passes `verify`) | closed segments are **anchored**: an HMAC over the checkpoint with a key kept **outside** the store (`~/.config/vrsi/anchor.key` or `VRSI_ANCHOR_KEY`) |
| permissions | files created 0600 for secrets | every file 0600 / directory 0700; refuse stores whose files are group/world accessible (POSIX) |
| encryption | optional (`init --encrypt`) | optional; `--require-encryption` refuses plaintext stores |

The policy is always supplied by the caller (code, CLI flag, environment variable). It is **never read from the store**,
because the store is the thing we do not trust.

Check what is active: `vrsi zerotrust status [STORE]`. Fix permissions: `vrsi zerotrust harden STORE`.

### Debug switch for the dashboard login

The login and the `Host` check are part of the baseline. For short debugging sessions they can be switched off with an
explicitly named flag:

```bash
vrsi serve STORE --insecure-debug-no-auth
```

It prints a large warning on startup, keeps loopback-only binding and read-only access, and is refused together with
`--zero-trust`. There is no environment variable or config-file equivalent, so it cannot be left on by accident.

## 2. Threat model

In scope:

* **Accidental exposure** of experiment data: nothing is sent unless you start `vrsi-center uplink`, and then only the metrics
  table (numbers and the names of runs and stages) to the centre you name; loopback-only store dashboard; data
  minimisation (hashes and HMAC pseudonyms instead of raw text); optional encryption at rest.
* **Other local web pages** reading the dashboard (CSRF, DNS rebinding): login + `Host` check + `SameSite=Strict` + CSP;
  the data API is GET-only, and the login forms are accepted only from the page itself (`Origin` check).
* **Someone on the network between sub-node and centre node**: TLS 1.3 with the certificate of the other side pinned on
  both sides, no RSA; the centre accepts only a table that passes a strict cell-by-cell check and holds numbers only.
* **The default login** `admin` / `admin` is public knowledge. Until you change it, anyone who can reach the page can
  log in; the page and the start-up output say so every time.
* **Silent edits** of the log (by a tool, a script, a person or a buggy loop): hash chain, canonical form check,
  gap-free sequence numbers, checkpoints and sidecars detect insertion, deletion, reordering, truncation and editing.
* **Full rewrite** of the store by someone who can write the store but not the anchor key: detected in strict mode.
* **The RSI loop gaming its own evaluation**: holdout results are only available through a metered pass/fail gate with a
  declared budget; E4 requires the budget to be respected; every reuse answer is logged.
* **Supply chain**: zero runtime dependencies for the core; optional extras are well-known (`cryptography`, `pyarrow`); no
  install scripts in the npm package; releases are planned with PyPI Trusted Publishing and npm provenance.

Out of scope (you need OS-level controls for these):

* An attacker with your user account or root on the machine (they can read keys in memory or on disk).
* An attacker who holds both the store and the anchor key.
* Availability: anyone who can write the store directory can delete it. Keep backups.
* Side channels, and the security of your RSI loop, models and evaluators themselves.

## 3. Encryption at rest (optional)

Off by default; `pip install "vrsi[crypto]"`, then `vrsi init STORE --encrypt` or `Recorder(..., encrypt=True)`.

* Per-line AEAD: AES-256-GCM (default) or ChaCha20-Poly1305. No RSA anywhere.
* Nonce = segment number (4 bytes) ‖ sequence number (8 bytes): unique by construction, never random.
* AAD = the canonical outer envelope, so ciphertext cannot be moved to another position.
* A fresh data key per segment, wrapped by a key-encryption key derived with Argon2id (t=3, p=4, m=64 MiB) or, where the
  OpenSSL build lacks Argon2id, scrypt (N=2^17, r=8, p=1); or a raw 32-byte key file.
* The hash chain is computed over ciphertext, so `vrsi verify` (and the npm verifier) can check integrity without the key.
* Destroying a segment's wrapped key (`vrsi gdpr shred-segment`) makes that segment unreadable while the chain stays
  verifiable (crypto-shredding).
* A lost passphrase cannot be recovered. That is intended.

Before distributing encrypted builds in some jurisdictions (for example export notifications, or national algorithm
requirements in China), get legal advice.

## 4. Secrets on disk

| file | content | who creates it |
|---|---|---|
| `STORE/keys/pseudonym.key` | HMAC key for item-id pseudonyms | first `Recorder` on the store |
| `STORE/keys/NNNNNN.dek` | wrapped (encrypted) segment data keys | encrypted stores |
| `STORE/keys/payload/...` | per-subject / per-item payload keys | payload store, if enabled |
| `~/.config/vrsi/anchor.key` | zero-trust anchor key | strict mode, first use |

All are created with `O_EXCL` and mode 0600. Keep them out of version control (the repository `.gitignore` excludes stores
named `*-store/`, `keys/`, `payload/`, `*.key`). Back up the anchor key separately from the stores.

## 5. Recommendations

* Run long experiments with strict mode on; turn it off when you need to poke at files by hand.
* View remote dashboards through `ssh -L`, never by exposing ports.
* Keep payload storage off unless you must keep raw content; see [gdpr.md](gdpr.md).
* Verify before you trust exported numbers: `vrsi --zero-trust verify STORE && vrsi export ...`.
