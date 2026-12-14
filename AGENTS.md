# Working in this repository

Plugins for Hermes Agent, installed by folder with `hermes plugins install OWNER/REPO#FOLDER --ref COMMIT`. The [README](README.md) describes each one.

- This repository is public. Nothing private is tracked: no agent, person, account, channel or machine names, no identifiers, no credentials, no captured provider output. Test fixtures are synthetic.
- One folder per plugin, named after the plugin, holding `plugin.yaml` and `__init__.py`. A plugin uses only Hermes's documented hooks and middleware and never patches Hermes.
- A plugin that works around an upstream problem names the upstream issue in its docstring, and the README says when it can be removed.
- A plugin acts only on the provider it is written for, never mutates what it is given, and lets every failure of its own fall back to Hermes's normal behavior.
- Every plugin has offline tests in `tests/`, with no network and no dependency: `python3 -m unittest discover -s tests`. They must pass before a commit.
- Every plugin has a `check.py`: a self check of the installed plugin through Hermes's own chains, with no network and no model call, exit 0 on success. The kits run it instead of keeping their own probe.
- A release is a tag `vX.Y.Z` on `main` together with a GitHub release of that tag. Installers pin a release's commit and read the release's publication date for their minimum age, so a tag without a GitHub release is not a release.
- A change in behavior bumps the plugin's `version` in its `plugin.yaml`.
- Never commit or push without the owner's approval.
