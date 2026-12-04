# Agent rules

These rules apply to every agent working in this repo. They override defaults.

## Project

Remedy Transcription is a Tauri 2 desktop app: a React/TypeScript UI over a Rust core.

- `frontend/`: React + TypeScript + Vite UI. Local Whisper runs in a web worker via `@huggingface/transformers`; models download from Hugging Face on first use. Tests are vitest, next to the code (`*.test.ts(x)`).
- `src-tauri/`: Rust core. `src/gemini/` is the Gemini cloud engine (client, chunking, credentials in the OS keychain), `src/sidecar.rs` runs yt-dlp/ffmpeg/ffprobe, `src/store.rs` is persistence, `src/commands.rs` holds the Tauri commands.
- `scripts/fetch-sidecars.sh`: downloads the sidecars into `src-tauri/binaries/`; the Apple Silicon ffmpeg/ffprobe are pinned by SHA-256. `scripts/build-release.sh`: the signed, notarized release.
- `tools/check_client_terms.py`: the client-term guard (stdlib Python). `tools/client_terms_hash.py` computes its hash secret.
- `.github/workflows/`: `tauri-ci.yml` (guard, macOS/Windows/Linux build checks), `release.yml` (notarized build and verification).

## Commands

Run from the repo root. This is the CI order; Node comes from `.nvmrc` (22).

```bash
python3 -m unittest discover -s tools -p 'test_*.py' -v
python3 tools/check_client_terms.py
npm ci
npm --prefix frontend ci
npm run frontend:build
npm --prefix frontend run lint
npm --prefix frontend test
./scripts/fetch-sidecars.sh
cargo check --manifest-path src-tauri/Cargo.toml
cargo test --manifest-path src-tauri/Cargo.toml
```

- In the sandbox, the guard's own `git ls-files` cannot read `~/.gitconfig`. Run both guard commands with `GIT_CONFIG_GLOBAL` pointing at an empty file in `$TMPDIR` (that prefix is fine on `python3`; never on `git`).
- `cargo check` needs the frontend built and every sidecar in `src-tauri/binaries/` first: `tauri-build` checks each `externalBin`.
- Rust is not installed on the dev Mac, and its tests bind local `httpmock` servers, which the sandbox blocks. CI is the Rust gate; say so in the PR rather than claiming a local Rust pass. Without `rustc`, pass the triple: `./scripts/fetch-sidecars.sh aarch64-apple-darwin`.
- The `#[ignore]`d Gemini live probes spend money and need `GEMINI_API_KEY`. Run them only when the user asks.
- `.claude/settings.json` `env` points the npm and cargo caches, and `HF_HOME` for any Hugging Face tooling, at `.cache/` under the directory you run from, so downloads stay out of the home folder; run from the repo root. transformers.js ignores `HF_HOME`: in Node it caches inside `node_modules`, and in the app it uses the webview's own cache.

## Releases

Ship with `npm run release` (`scripts/build-release.sh`), never `npm run build`, which produces a signed but unnotarized `.dmg` that Gatekeeper refuses. Credentials live in a gitignored `.env.local`. In `release.yml`, a `v*` tag builds and publishes only when the signing secrets exist and `spctl` reports `source=Notarized Developer ID`. Every published release is then downloaded and checked again, which reports a bad release after the fact rather than blocking it. Details: the README's "Cutting a release". The user tags and publishes.

## Neutral naming

This repo is public. Use neutral or synthetic names everywhere: code, docs, tests, fixtures, filenames, branch names, commit messages, PR text and comments. Institution, client and person names never appear. `tools/check_client_terms.py` scans tracked files and paths against hashed terms in CI; run `python3 tools/check_client_terms.py` before every commit and treat a hit as a blocker (without the secrets it only prints a skip notice; see "Guard secrets"). When it flags a line, reword it; add to `ALLOWED_STRINGS` only for a genuine non-client collision. The guard never sees commit messages, branch names or PR text: keeping those neutral is your job.

### Guard secrets

The guard's salt and hashes are not in the tree. It reads them from two environment variables, which CI fills from repository secrets of the same names:

- `CLIENT_TERMS_SALT`: the salt, a string.
- `CLIENT_TERMS_HASHES`: lowercase hex SHA-256 digests, comma- or whitespace-separated. Anything else fails the guard; the error never echoes the value.

Behaviour when either value is missing:

- CI sets `CLIENT_TERMS_REQUIRED=1` on a push to `main` and on a PR from a branch of this repo not triggered by Dependabot. There the guard fails (exit 2).
- Fork PRs, Dependabot PRs and local runs: the guard skips with a notice (exit 0). Agents never get the values, so a local run skips; CI is the gate.

Only the user sets or rotates the secrets. Agents must never write, print or log a salt, a hash value or a client term, and never try to recover one. To rotate, the user:

1. Makes a new salt with `python3 -c "import secrets; print(secrets.token_hex(32))"` and stores it as `CLIENT_TERMS_SALT`.
2. Lists the terms one per line in a file outside the repo (plurals and variants as their own lines), then runs `python3 tools/client_terms_hash.py < that-file`. It takes the salt from `CLIENT_TERMS_SALT` or prompts for it without echo, and prints only the comma-separated digests.
3. Stores that line as `CLIENT_TERMS_HASHES`, and adds both as Dependabot secrets too if Dependabot PRs should run the guard.

## Data

Use public or synthetic audio and transcripts only.

## Models

- Provider: Claude. Engineering work uses the `mattpocock-skills` skills (`tdd`, `diagnosing-bugs`, `code-review`, `pr`, and the rest).
- Reach other models only through the loopback tunnels: 127.0.0.1:12346 (Studio) and 127.0.0.1:12345 (M2).
- Send `"stream": true` on every request.
- Use local (non-`:cloud`) model tags.
- If a port is down, report it and stop.
- Hard limits: no model processes on the dev Mac (Ollama, MLX, llama.cpp and the like), nothing on port 11434, and no SSH or `launchctl` to the model hosts.

## Sandbox and account isolation

Work inside this repo and its worktrees; that is the whole boundary.

- Leave the rest of the home folder alone: `~/.ssh`, `~/.aws`, `~/.config`, `~/.gitconfig`, `~/.coderabbit`, `~/Library`, the keychain, shell rc files, other projects.
- One read-only exception: `sandbox.filesystem.allowRead` re-opens `~/Library/Application Support/fnm`, where fnm keeps the Node installs; without it no `node` or `npm` command runs in the sandbox. The rest of `~/Library` stays denied, and nothing there is writable.
- Plain standalone `git`, `gh`, `coderabbit` and `cr` commands run outside the sandbox, so its file rules don't bind them. Pass them only files inside this worktree or `$TMPDIR`. This rule is binding; the deny list in `.claude/settings.json` is a best-effort backstop.
- Use only the git/gh access you are given. No `security` command, no browser profiles, no other tokens.
- Keep installs project-local. No global installs or system config changes.
- Test a block with a non-existent canary path; never read a real account file, even to prove a deny.
- Put scratch files in `$TMPDIR` and delete them when done.

## git and gh

- Run each git command on its own: no chains, pipes, subshells or heredocs around git.
- Pass PR, issue and commit text with `--body-file` (or `-F`), and write those files with the editor tool, not heredocs or `sed -i`.
- Identity: `johnnyrobot <174211481+johnnyrobot@users.noreply.github.com>`. `.claude/settings.json` sets it through `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME` and `GIT_COMMITTER_EMAIL` in `env`. Start every git command with `git`: a command with an env-variable prefix misses the `git *` sandbox exclusion and runs sandboxed. `git -c` and `git config` are denied; leave git config unchanged.
- Before every push, run `git log --format=%ae origin/main..HEAD`. Every line must be the noreply address above. If one is not, fix the commit with `git commit --amend --only --no-edit --reset-author` as a plain command (or reword the branch's commits) and check again.
- Push `main` only fast-forward; never force-push it.
- Delete remote branches only when asked, and never with a colon refspec (`git push origin :branch`). No permission rule can express that form, so this line is the guard.

## Pull requests

Open a PR when the work is complete. Open it as a draft first: CodeRabbit skips drafts, so request its review with an `@coderabbitai review` comment.

Before marking a PR ready:

1. Run `coderabbit review --agent --base main --gate major` as a plain command (the `code-review` skill). Exit 2 means a major or critical finding. If local `main` lags `origin/main`, pass `--base origin/main`. If the CLI refuses for quota, write "CLI refused (quota)" in the PR and rely on the CodeRabbit GitHub check.
2. Run `mattpocock-skills:code-review` alongside it.
3. Fix or answer every finding from both, in the PR body.
4. Wait for CI to go green.

A PR is ready only once it is reviewed and CI is green. The user merges.
