# Contributing to Portwright

Thanks for helping. Portwright is a deterministic converter: the same input always gives the same output, and it
never calls an LLM. Changes keep it that way.

## Sign your commits (DCO)

Portwright uses the [Developer Certificate of Origin](https://developercertificate.org/) instead of a CLA. By adding a
`Signed-off-by` line to a commit you certify that you wrote the change, or otherwise have the right to submit it
under the project's license (Apache 2.0):

```
Signed-off-by: Your Name <you@example.com>
```

`git commit -s` adds it. The name and email must match the commit's author. A check on every pull request rejects
commits without it. To sign commits you already made: `git rebase --signoff main`, then force-push your branch.

## Before you open a pull request

```bash
uv sync
./.venv/bin/python -m black .
./.venv/bin/ruff check . --fix
./.venv/bin/mypy src/portwright
./.venv/bin/pytest -q -m "not slow"
```

For the JS/TS package: `cd packages/js && npm install && npm test`.

- A conversion change comes with a test (an input and its expected output).
- A Robot Framework mapping change updates its row in `docs/rf-mapping-review.md` and its paired case in
  `tests/rf_probe/`.
- When something cannot be converted faithfully, leave a `# TODO: [portwright]` comment with guidance rather than a
  guess: a converted test that silently does something else is worse than an open TODO.
- Changes to the stdout lines follow `spec/stdout-contract.md`; agents parse them.

## Review

The maintainer reviews and merges every pull request. Open an issue first for a larger change, so we can agree on
the approach before you build it.

## License

Contributions are licensed under the Apache License 2.0, the same as the project.
