# Changelog

All notable changes to **vesper-runtime** are documented here.

The package version in this tree is 0.2.0. The README status line is **v0.2.0 experimental**.

This project is early and iterative. It is not a finished product. Versions follow [Semantic Versioning](https://semver.org/) while pre-1.0. `0.x` may break.

The format is based on [Keep a Changelog](https://keepachangelog.com/).

The roles this tool does not fill are in [getting-started.md](getting-started.md#what-this-tool-is-not).

---

## [Unreleased]

### Security

- **Breaking for installs: the P-256 backend is now `cryptography`, not `ecdsa`.** `python-ecdsa` has a timing side channel on P-256 signing and key generation (DB-001, GHSA-wj6h-64fc-37mp) and upstream will not fix it. `cryptography` uses OpenSSL's constant-time code. `pyproject.toml` now requires `cryptography>=50.0.0` and no longer lists `ecdsa`. Run `pip install -e .` again, or `pip install 'cryptography>=50.0.0'`. Merged in PR #9 (merge commit `1d8dc91`).
- Nothing on disk or in a signature changed. Existing `identity/edcsa-p256.priv` files, `public.json`, `kid` values and signatures made with `python-ecdsa` load and verify as before. `fixtures/ecdsa-compat.json` and `tests/test_ecdsa_compat.py` check that.
- `crypto.ecdsa_available()` keeps its name and now means that `cryptography` imported. `crypto._load_ecdsa` is kept as an alias of `crypto._load_backend`.
- The 'no silent HMAC fallback' rule is unchanged, and its error messages now name `cryptography`.

### Docs

- DB-001 in [disclosurebulletins.md](disclosurebulletins.md) is now `fixed`, naming merge commit `1d8dc91` (PR #9). The earlier `accepted` reasoning stays in the bulletin as the record.
- DB-001 in [disclosurebulletins.md](disclosurebulletins.md) no longer links to this repository's Dependabot alert page, which is not publicly reachable. The public GitHub advisory, upstream advisory, and NVD CVE links remain.
- Added [RESPONSIBLE_USE.md](RESPONSIBLE_USE.md), [DISCLAIMER.md](DISCLAIMER.md), and an authorized-use section in the README. These are statements of intent. They do not change the Apache License 2.0, and you remain free to use the software under that license. SECURITY.md now lists main / v0.2.0 as the supported line and has a Report misuse section.

### Changed

- Added a GitHub Actions check, `.github/workflows/dco.yml`, that fails a pull request if any of its commits is missing a DCO `Signed-off-by` line. It checks only the pull request's own commits and skips merge commits.
- CONTRIBUTING.md now says the DCO sign-off is required on every commit and enforced by the `dco` check, and notes that cryptographically signed commits (GPG or SSH, shown as Verified on GitHub) are preferred but not required.

---

## [0.2.0] - 2026-11-25

### Security

- **Breaking: no silent HMAC fallback.** When the `ecdsa` package did not import, `init` used to create a shared-secret HMAC key (`identity/hmac.key`) without saying so. With an HMAC key, anyone who can verify a snapshot can also forge one. Now `init` (and `--dry-run init`) exits `2` with a message to install `ecdsa` and writes nothing, unless the loudly named `VESPER_INSECURE_ALLOW_HMAC_FALLBACK=1` is set, which prints a warning on every use. An existing HMAC workspace is verify-only: `verify` keeps working, and `fork` refuses to sign without the opt-in. The move to ECDSA is in [docs/forks.md](docs/forks.md#moving-off-an-hmac-key). (Residual item from the shared-compute review.)

### Fixed

- State-machine audit, November 2026. Details are in [docs/security/state-machine-audit-2026-11.md](docs/security/state-machine-audit-2026-11.md) and DB-002.
  - **F4:** `fork`, `remember`, `link` and `sleep` hold an exclusive `flock` on `<workspace>/.lock`. `fork` journals the commit in `.fork-pending.json`, and the next command finishes or discards an interrupted fork.
  - **F5:** `init` writes `.init-in-progress` and classifies the workspace. A half-built workspace can be finished with `vesper init --resume`. `init` refuses a `state.json` that has no `identity/`.
  - **F7:** `VerifyResult` is `Verified | Rejected`, and the reasons are the `Reject` StrEnum. Output and exit codes are unchanged.
  - **F11:** loading state refuses an item whose `tier` disagrees with its list. Run `vesper schema heal --write` to fix one.
  - **F12:** `Identity` is `EcdsaIdentity | HmacIdentity`.
  - A failed atomic write removes its temp file. `export` uses the key filename constants from `vesper.paths`.

- `schema heal --write` keeps an existing mode that is a non-zero subset of `0644`. A `0600` notes file stays `0600`. A new file, or a wider mode, is written as `0644`.
- `vesper init` sets the workspace directory you named to mode `0700`, including a directory that already existed. Parent directories are left alone. A symlinked workspace root is refused.
- If an audit scan finds PEM-shaped text, `fork_verified.json` is rewritten as JSON `null`, the scan line does not repeat the marker, and `pass` stays false.
- `verify --head` ignores a sibling file that does not verify. A sibling that verifies and has a larger integer `created_unix` is still `replay`. JSON `true` is not treated as a timestamp. A crash that leaves a newer signed fork beside a stale head still returns `replay`.
- The identity object's text form does not include key bytes.
- Dry-run init prints `identity/hmac.key` when the `ecdsa` package did not import, and `identity/edcsa-p256.priv` otherwise.

### Docs

- 2026-11-25: [docs/threat-model.md](docs/threat-model.md) now says plainly that agents sharing one operating-system account share one signing key, that ECDSA `verify` does not by itself say which agent's key signed, and how to give each agent its own account, workspace, and pinned `kid`. The README and [docs/workspace.md](docs/workspace.md) link to it. (Residual item from the shared-compute review.)
- 2026-09-30: rewrote the human guides and added [docs/glossary.md](docs/glossary.md), [docs/commands.md](docs/commands.md), [docs/workspace.md](docs/workspace.md), [docs/schema.md](docs/schema.md), [docs/memory.md](docs/memory.md), [docs/forks.md](docs/forks.md), [docs/audit-export.md](docs/audit-export.md), [docs/threat-model.md](docs/threat-model.md), and [docs/faq.md](docs/faq.md).
- 2026-09-30: added [disclosurebulletins.md](disclosurebulletins.md). The first entry records the `python-ecdsa` P-256 timing advisory, GHSA-wj6h-64fc-37mp, which has no patched release.
- 2026-09-30: rewrote [docs/audit-export.md](docs/audit-export.md) so each exported file, plan promise, critic heading, and score check is explained in plain language.
- 2026-09-30: rewrote [docs/commands.md](docs/commands.md) so each command, flag, and verify result is explained in plain language.
- 2026-09-30: rewrote [docs/forks.md](docs/forks.md) so the signed fields, parent rules, filename rule, and verify order are stated in complete sentences.
- 2026-09-30: rewrote [docs/glossary.md](docs/glossary.md) so each term is a complete definition followed by the rule this version enforces.
- 2026-09-30: rewrote [docs/memory.md](docs/memory.md) so the four lists, the thresholds, and the sleep order match the implementation.
- 2026-09-30: rewrote [docs/schema.md](docs/schema.md) so check and heal state the fields, the defaults, and the refusals the code enforces.
- 2026-09-30: rewrote [docs/threat-model.md](docs/threat-model.md) so T1 through T8 match the checks the code runs, including the limits those checks do not cover.
- 2026-09-30: rewrote [docs/workspace.md](docs/workspace.md) so the folder layout, the file modes, and the places not to store the key match init.

---

## [0.1.0] — 2026-09-30 — Phase 1 MVP

First public slice. Local only. No model API.

### Added

- Workspace init with an identity directory at mode `0700` and a private key at mode `0600`.
- ECDSA P-256 signatures over SHA-256 of canonical JSON. HMAC-SHA256 is the fallback when the `ecdsa` package does not import.
- Four-tier memory: STM cap 100, semantic decay (`lambda` 0.02 per hour), graph prune, LTM promotion. `sleep` takes an injected `--now`.
- Uni Schema v2 check and heal. Heal fills documented structural defaults. It does not invent a character id.
- `vesper fork` and `vesper verify`, including parent hash checks and a refusal of a file whose name does not match the signed name.
- `vesper export --audit` writes `plan.md`, `evidence.md`, `critic.md`, `score.json`, `state_hash.txt`, and `fork_verified.json`.
- Task `tasks/001-heal-or-die.md` and `examples/passing-audit/`.
- Tests for forged signatures, weak key modes, decay, and path traversal.

### Notes

- The on-disk ECDSA key filename is `identity/edcsa-p256.priv` (the v0.1 layout name).
- `vesper verify PATH` loads a workspace key only when the file's `algo` is `hmac-sha256`. ECDSA verification uses the public point inside the fork.
- Identity files and audit files are opened with `O_NOFOLLOW`. A symlink is refused. Modes are set with `fchmod` on that descriptor.
- The key id is the first 16 hex characters of SHA-256 over the uncompressed public point. That is an identifier. The signature is the check.
- Getting started states the AS IS warranty, the roles this tool does not fill, and how to create, back up, and destroy a workspace key.
