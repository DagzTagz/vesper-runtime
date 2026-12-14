# Contributing to vesper-runtime

Unofficial DagzTagz project. Not an xAI, SpaceXAI, or Grok product. This runtime does not call the Grok API. The full list of roles it does not fill is in [getting-started.md](getting-started.md#what-this-tool-is-not).

This is a community repository under the DagzTagz name. DagzTagz owns it. Grok Build may draft a patch under the contributor’s own account and terms. Humans review the patch.

You do not need to be a cryptographer to help. A clear bug report, a doc fix, and a careful reading of `evidence.md` all count.

## Smallest useful patch

Send the smallest change that fixes one mistake.

A doc sentence that was wrong is enough. A code fix needs a test that fails before the change and passes after it. Do not bundle a new command with a wording change. Do not rename `identity/edcsa-p256.priv` in a v0.1 patch. That spelling is the on-disk name.

## Before you start

1. Read [README.md](README.md) and [getting-started.md](getting-started.md).
2. Read [SECURITY.md](SECURITY.md) and [disclosurebulletins.md](disclosurebulletins.md) before you touch keys, `crypto.py`, or `pyproject.toml` dependencies.
3. Read [ROADMAP.md](ROADMAP.md) so a patch does not add a wallet, a network client, or a model call.

Small fixes can be a pull request. A new signature scheme, a new dependency, or a license change needs an issue first.

Security reports go through [SECURITY.md](SECURITY.md). Do not file them as public issues.

## Ground rules

- Prefer a short patch that keeps the threat model over a convenient bypass.
- Do not weaken the `0600` / `0700` checks so a test can pass. Do not chmod a weak key and continue.
- Do not add a dependency other than `cryptography`. The standard library is the default. No numpy, no web framework, no cloud SDK.
- `src/vesper/crypto.py` is the only module that reads or writes private key bytes.
- Tests use `tempfile` (pytest’s `tmp_path`) and an injected `now`. Do not `sleep` for decay.
- Test keys are generated at test time and destroyed with the temp directory. Do not commit a private key, a `.env`, or `workspace/`.
- No GPL-incompatible copyleft.
- Do not vendor the `cryptography` package. Notice it in [NOTICE](NOTICE).
- Apache-2.0. Copyright DagzTagz contributors. The work is AS IS. There is no warranty of fitness for a particular purpose, no warranty of merchantability, and no warranty of non-infringement.

## Setup

```bash
git clone https://github.com/DagzTagz/vesper-runtime.git
cd vesper-runtime
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q
```

What good looks like: pytest exits 0 and the summary line ends in `passed`.

What failure means: a `failed` line is the patch you have not made yet, or a local key file the tests refused. Do not chmod a key to get a green line.

Work on a branch. Fork if you do not have write access.

## Tests that must stay honest

A change to schema, memory, forks, or keys needs a test that would fail if the check were deleted.

In particular:

- `fixtures/forged-fork.json` must be passed to `verify` and must exit 2
- Decay must move a weight when `now` is later than `ts`, and must not move it when `now == ts`
- A mode `0644` key must be refused and left at `0644`
- A name containing `..` must be rejected
- `schema heal --write` on a mode `0600` file must leave it at `0600`

`vesper export --audit` on a real workspace is the bundle a reviewer can read. Do not hand-edit `score.json` to flip `"pass"` to true.

## Pull requests

One concern per PR. Say what changed, why, and the command you ran.

Commit subjects, present tense:

```text
fix: refuse a private key that is not mode 0600
docs: describe identity rotation in getting-started
```

Every commit needs a DCO sign-off. See [Sign off your commits](#sign-off-your-commits) below.

## Sign off your commits

Every commit in a pull request must have a sign-off. This is required. An automatic check named `dco` runs on each pull request and fails if any commit in that pull request is missing one. The check looks only at the commits in the pull request, not at older history on `main`.

A sign-off is one line at the end of the commit message:

```text
Signed-off-by: Your Name <your.email@example.com>
```

By adding it, you certify the Developer Certificate of Origin (DCO), a short statement that you wrote the change or otherwise have the right to submit it under this project's license. You can read it at https://developercertificate.org/.

Add it when you commit. The `-s` option (a lowercase s) adds the sign-off:

```bash
git commit -s -m "docs: short description of the change"
```

Git uses the name and email from your git settings for that line. If you have not set them yet, run these once, with your own name and email:

```bash
git config --global user.name "Your Name"
git config --global user.email "your.email@example.com"
```

If a commit is missing the sign-off:

- On your most recent commit, run `git commit --amend -s --no-edit`. This adds the sign-off to that commit without changing its message.
- On older commits in your branch, run `git rebase --signoff main`. This adds the sign-off to each of your commits since `main`.

If you already pushed the branch, push again with `git push --force-with-lease`.

### Cryptographic signatures (preferred, not required)

A cryptographic signature is different from a sign-off. It is made with a GPG or SSH key, and GitHub shows it as a green **Verified** badge next to the commit. Cryptographically signed commits are preferred but not required. The `Signed-off-by` line above is still required either way. To set up signing, see GitHub's guide: [Signing commits](https://docs.github.com/en/authentication/managing-commit-signature-verification/signing-commits).

If an AI tool wrote part of the diff, say so in the PR. You still own the explanation. Do not paste private keys into a hosted model.

## Bugs and ideas

Include what you ran, what you expected, what happened, the OS, and the Python version. Redact paths that contain a home directory if you want to. Never paste a private key.

Feature requests should name the problem first. If the idea needs a network call or a new cryptographic primitive, it is out of scope for this repo.

## Conduct

Be kind. Stay on the patch. No harassment. Credit other people’s work. Maintainer scope decisions are about the kernel, not about the person.
