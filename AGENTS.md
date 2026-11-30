# Working in this repository

Notes for whoever — person or agent — is changing this checkout. They are the
rules the work here has settled into, not a style guide.

## Where things are

- `docs/architecture.md` — the start-here code map: the layers, the first file
  to open for each task, the units each module option group creates, and what
  the repo-root `result*` entries mean.
- GitHub issues in `MBanucu/phone-link` — the wishlist: one issue per wish, with
  what is wrong today and what "done" means, ordered by the tracker. File
  through `.github/ISSUE_TEMPLATE/`; close it with `Closes #N` in the PR that
  lands the work.
- `CHANGELOG.md` — Keep a Changelog, with entries written as "what was wrong
  and what it is now", not as a diff summary.
- `README.md` — the operator's view: every script, every option, every module
  setting.
- `lib/python/phone_link/` — one function per command, `bin/` is a wrapper each;
  `phone_doctor/` is the checker, one module per symptom group. The full recipe
  for a new command is `docs/commands.md`.
- the proxy app is a project of its own: `MBanucu/phone-link-proxy` holds its
  source, `build.sh`, its flake, its live harness and its releases, and its own
  README is the manual for the adb contract, the panel and the settings. This
  checkout consumes it: `phone-proxy-install` downloads a release, the doctor
  reports the version the phone says and whether a newer release exists. Nothing
  here builds or compiles the app.
- `tests/python/` — hermetic suites with stub `adb`/`curl`; they run inside
  `nix flake check` as `python-tests` and need no phone, no root and no network.
  `tests/run` and `tests/*.test.sh` remain for a shell suite an issue justifies;
  there are none today.
- The boundary: `MBanucu/phone-link` is this checkout (scripts, NixOS module,
  docs, tests); `MBanucu/phone-link-proxy` is the Android app (source, build,
  releases). Issues follow the same split — file app work in the proxy repo.
  The ownership table, version policy and change order are in
  `docs/proxy-boundary.md`.

## Rules

- **File an issue first.** Before building a feature the user asked for, file it
  in the repository that owns the code — `MBanucu/phone-link` for the laptop
  side, `MBanucu/phone-link-proxy` for the app — using the issue templates.
  Close it with `Closes #N` in the PR that lands the work. A bottleneck found
  while working — something that slows development down or makes a command lie —
  is a wish too, even if nobody asked for the fix yet.
- **Shell stops at the edges.** Python carries anything with branching, state,
  parsing, retries or structured output — commands, the decisions a unit makes,
  harnesses. Shell is only the generated `bin/` shims, the two `tests/live/`
  launchers, an `ExecStart` hook that `exec`s one Python module, and Nix
  activation snippets. A new shell file over about 40 lines, or a new
  `tests/*.test.sh`, needs an issue saying why Python is not the answer;
  `docs/commands.md` has the detail and names `tests/check.sh` as the one
  sanctioned large shell file.
- **Conventional Commits**, one change per commit: `feat(scope): …`,
  `fix(scope): …`, `test(live): …`, `docs: …`, `chore(release): …`. The
  footer is `Co-Authored-By: Codebuff <noreply@codebuff.com>` and nothing else.
- **No secrets in scripts or in the repository.** Passwords come from
  `$PHONE_SECRETS` or `/etc/nixos/phone-socks-secrets` at run time; a readable
  copy is linked at `~/.config/phone-tools/phone-socks-secrets`, so device work
  does not need `sudo` just to read the PIN. The PIN never goes on a command
  line, in a log or in an issue.
- **The live drivers import once.** `tests/live/*.sh` are launchers; the run
  lives in `tests/live/phone_live/`. Editing a Python module while a run is
  executing no longer re-reads a half-written file, but do not replace a
  launcher mid-run: the next invocation is what should see the change.
- **A speed claim needs a measurement.** Say what was measured and by how much,
  or leave the number out.
- **A release is the agent's decision.** When a change needs a tag before a
  consumer can use it, do the whole release in the same piece of work: bump
  the version, make sure CI is green, tag `vX.Y.Z`, push it, verify the
  published coordinate resolves and record the result in `CHANGELOG.md`. Do not
  stop to ask; green CI, one issue per PR and no secret in the artifact are the
  gates that remain.
- **Leave the tree green.** `bash tests/check.sh fast` (format, shellcheck,
  python, module and script, stopping at the first failure) before pushing;
  `nix flake check` is the gate CI runs. `tests/check.sh all` is that same
  command. `shellcheck -S warning`, `actionlint` and `nixfmt` where they apply.
  Fix the cause of a failing check; never weaken an assertion to make one pass.

## Working the issue backlog autonomously

When asked to work the backlog and not report back until it is empty:

1. Read the open issues (`gh issue list -R MBanucu/phone-link`) and order them
   by your own judgement: small and unblocking first, then the ones that make
   the tools more honest, then the long ones. Say the order in the first commit
   message if it is not obvious.
2. Take one issue at a time: refine its body if it is vague, do the work,
   document it (`README.md` and `CHANGELOG.md`), run the affected suites, then
   commit and close it with `Closes #N` in the PR. One issue per PR.
3. Add issues as you go — especially for the phone doctor, whose job is to be
   right about the phone, and for anything that made this work slower or less
   sure than it should have been. Fix them in the same run when they are small.
4. Cut a release when a coherent set has landed: bump `version` in `flake.nix`,
   move `## [Unreleased]` into a dated section with its comparison link, commit
   `chore(release): X.Y.Z`, tag `vX.Y.Z`, push `main` and the tag. This
   repository publishes nothing but the tag (the app has its own releases), so
   there is no workflow to watch.
5. Some issues are not an agent's to finish: creating a repository, a store
   account, a signing identity. Leave them open, make them narrower if the rest
   can be done (a piece that *is* buildable), and say why they were left.

## The phone is not a fixture

It is somebody's daily uplink. Prefer `--check`, `--dry-run` and read-only
paths; when a change needs the phone, say what it costs (an uninstall clears the
app's saved proxies) and put it back the way it was found — the app's saved
configuration, its listener port, its battery exemption.
