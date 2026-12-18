# Working in this repository

One plugin for Hermes Agent, `hermes-venice-fixes`, at the root of the repository: Hermes installs it with `hermes plugins install OWNER/REPO` and updates it with `hermes plugins update --yes`. The [README](README.md) describes each fix.

- This repository is public. Nothing private is tracked: no agent, person, account, channel or machine names, no identifiers, no credentials, no captured provider output. Test fixtures are synthetic.
- The plugin stays at the root. Hermes updates only a plugin that is a whole repository; one installed from a folder of a repository is skipped by `hermes plugins update --yes`.
- `main` is what every installed copy runs after its next update. Unfinished work stays on a branch.
- One module per fix, named after its provider (`venice_sealed_reasoning.py`) and registered from `__init__.py`. A fix uses only Hermes's documented hooks and middleware and never patches Hermes.
- A fix that works around an upstream problem names the upstream issue in its docstring, and the README says when it can be removed.
- A fix acts only on the provider it is written for, never mutates what it is given, and lets every failure of its own fall back to Hermes's normal behavior.
- Every fix has offline tests in `tests/`, with no network and no dependency: `python3 -m unittest discover -s tests`. They must pass before a commit.
- Every fix has a probe in `check.py`: the self check of the installed plugin through Hermes's own chains, with no network and no model call, exit 0 on success. Installers run it instead of keeping their own probe.
- A change in behavior bumps `version` in `plugin.yaml`.
- Never commit or push without the owner's approval.
