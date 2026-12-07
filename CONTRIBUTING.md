# Contributing

Thanks for helping with the deepidv Agent Identity SDK. This page covers setting up, running the checks, and what a good change looks like. To report a security problem, don't open an issue: see [SECURITY.md](SECURITY.md).

## Setup

You need [uv](https://docs.astral.sh/uv/) (`curl -LsSf https://astral.sh/uv/install.sh | sh`, or `brew install uv`). You don't need to install Python yourself: `.python-version` pins 3.10, the oldest version the SDK supports, and uv downloads it on first use.

```bash
git clone https://github.com/Deep-Identity-Inc/agent-identity-sdk.git
cd agent-identity-sdk
uv sync --all-extras
```

This creates `.venv/` and installs:

- the core dependencies;
- the optional `mcp` extra, which `AgentIdentity.mcp_session()` needs;
- the `dev` group (`pytest`, `pytest-asyncio`, `pytest-cov`, `respx`, `ruff`);
- the package itself, in editable mode, so changes under `src/` take effect without reinstalling.

Run everything through `uv run`, which uses `.venv` and the versions pinned in `uv.lock`. There's no need to activate the virtual environment.

```bash
uv run getai --help
```

## Checks

CI runs these on every pull request. Run them before you push.

| Check            | Command                                                                              |
| ---------------- | ------------------------------------------------------------------------------------ |
| Tests            | `uv run pytest`                                                                      |
| Tests + coverage | `uv run pytest --cov` (fails under 90%)                                              |
| Format           | `uv run ruff format` (CI runs `uv run ruff format --check`)                          |
| Lint             | `uv run ruff check` (`--fix` applies safe fixes, including import sorting)           |
| Types            | `uvx pyright@1.1.414 --pythonpath .venv/bin/python`                                  |

Run both of these before committing, because `ruff format` doesn't sort imports:

```bash
uv run ruff check --fix && uv run ruff format
```

Ruff's configuration is in `pyproject.toml`: lines up to 100 characters, double quotes, and the rule sets `E`, `W`, `F`, `I`, `UP`, `B`, `SIM` and `RUF`. To skip a rule on one line use `# noqa: <code>` with a reason. If you use VS Code, the Ruff extension (`charliermarsh.ruff`) with format on save uses the same settings.

## Tests

The suite is fully offline: HTTP is mocked with `respx`, and nothing calls a real service. It must stay that way, so a test never needs a key, a network or a particular environment.

- Every bug fix gets a regression test that fails without the fix.
- Every new public function gets a happy-path test and at least one failure test.
- Tests that check secrets (`tests/test_secrets.py`) plant a value and look for it in reprs and error messages. Keep that property when you add types that hold credentials.
- The tests under `tests/live/` call a real getai environment and are marked `live`. They are skipped by default, and never run on pull requests. To run them by hand:

  ```bash
  GETAI_LIVE_TESTS=1 GETAI_API_KEY=... GETAI_BASE_URL=... GETAI_PROOF_API=... \
      uv run pytest -m live tests/live
  ```

  Use a development or staging key, never a production one.

### The optional `mcp` extra

Only `src/getai_sdk/_mcp.py` may import `mcp`, and only when `mcp_session()` is called. Everything else must work without it. CI checks three installs on every supported Python:

| Goal                                   | Command                                                                                   |
| -------------------------------------- | ----------------------------------------------------------------------------------------- |
| Develop with the extra                 | `uv sync --all-extras`                                                                    |
| Check the core works **without** `mcp` | `uv sync`, then `uv run pytest`                                                           |
| Test against mcp 1.x                   | `uv sync --extra mcp`, then `uv pip install "mcp>=1.24,<2"` and `uv run --no-sync pytest` |
| Test against mcp 2.x                   | `uv sync --extra mcp`, then `uv run pytest`                                               |

`uv sync` without `--extra` removes `mcp` from `.venv`, which is how you check the core never imports it. Run `uv sync --all-extras` afterwards to get it back. `--no-sync` stops `uv run` from reinstalling the locked mcp 2.x over the 1.x you just installed.

### Minimum dependency versions

The versions in `pyproject.toml` must work, not just the latest. CI runs the suite with every dependency at its minimum:

```bash
uv run --isolated --resolution lowest-direct --extra mcp --python 3.10 pytest
```

If you raise or lower a floor, run this first.

## Dependencies

| Change                      | Command                           |
| --------------------------- | --------------------------------- |
| Add a runtime dependency    | `uv add <package>`                |
| Add to the `mcp` extra      | `uv add --optional mcp <package>` |
| Add a dev-only tool         | `uv add --dev <package>`          |
| Upgrade the locked versions | `uv lock --upgrade`               |

Commit `uv.lock` together with any change to `pyproject.toml`. Keep the runtime dependencies few: every one is a dependency of everyone who installs the SDK.

## Making a change

- Keep a change to one concern. A bug fix doesn't need surrounding cleanup.
- Write a clear commit message. This repository uses `update (area): what changed`, for example `update (attestation): Compare the URL path percent-decoded`.
- Update [CHANGELOG.md](CHANGELOG.md) under **Unreleased** for anything a user would notice.
- Update the README if you change the public API or a CLI command.
- Never put a private key, token or real ASID in a test, an example or a commit.

## Build

```bash
uv build
```

Writes the wheel and source distribution to `dist/`. You don't need to build before `uv run`; it's only for publishing.

## External drives

If the repository is on a different disk from uv's cache (for example an external SSD), uv warns that it can't hardlink and falls back to copying. The warning is harmless. To silence it, add this to `~/.config/uv/uv.toml`:

```toml
link-mode = "copy"
```
