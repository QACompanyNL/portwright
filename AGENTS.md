# Agent instructions

For coding agents working **on** Portwright's own code. To use Portwright to convert a test suite, see
[README.md](README.md#using-it-with-a-coding-agent) and [spec/stdout-contract.md](spec/stdout-contract.md).

The full guide (commands, architecture, conversion rules, constraints) is [CLAUDE.md](CLAUDE.md). It applies to
every agent, not only Claude Code. Contribution rules are in [CONTRIBUTING.md](CONTRIBUTING.md).

The essentials:

- `uv` only, never `pip`: `uv sync`, then run tools from `./.venv/bin/`.
- Before a change is done: `black .`, `ruff check . --fix`, `mypy src/portwright`, `pytest -q -m "not slow"`.
- Portwright is deterministic and never calls an LLM. What it cannot convert faithfully gets a TODO comment with
  guidance, never a guess.
- A Robot Framework mapping change updates its row in `docs/rf-mapping-review.md` and its paired case in
  `tests/rf_probe/`.
- A change to stdout follows `spec/stdout-contract.md` and its tests.
