# Hermes plugins

Plugins for [Hermes Agent](https://github.com/NousResearch/hermes-agent), one folder per plugin. Each is a small workaround for a problem between Hermes and a provider, written so it can be removed once the problem is fixed upstream. None patches Hermes: they use its documented plugin middleware and change only the request going out, never saved history.

| Plugin | What it fixes | Remove when |
|---|---|---|
| [`venice-sealed-reasoning`](venice-sealed-reasoning/) | Every tool turn fails with HTTP 400 on Venice for models that return sealed (encrypted) reasoning, from Hermes v0.23.2 on | Hermes stops masking sealed reasoning in both forms described below |
| [`venice-tool-images`](venice-tool-images/) | A model on Venice never sees screenshots that tools return | Hermes moves tool result images out of tool messages for custom endpoints, or Venice delivers them |

Both act only on Chat Completions requests to `api.venice.ai` and leave every other provider untouched.

## Install

Hermes installs a plugin from a folder of a Git repository. Pin the commit you reviewed:

```sh
hermes plugins install starknet-innovation/hermes-plugins#venice-sealed-reasoning --ref COMMIT_SHA --enable
hermes plugins install starknet-innovation/hermes-plugins#venice-tool-images --ref COMMIT_SHA --enable
```

`COMMIT_SHA` is a full 40 character commit of this repository. Without `--ref` Hermes installs the tip of `main`. Remove one with `hermes plugins remove NAME`.

Each plugin carries a self check that needs no network and no model. Run it on the interpreter Hermes runs on, after installing:

```sh
python ~/.hermes/plugins/venice-sealed-reasoning/check.py --source /path/to/hermes-agent
```

It loads the plugins the way Hermes does, sends a synthetic request through Hermes's own middleware and exits 0 when the plugin did its work. `--source` is only needed when Hermes's modules are not already importable.

## Update

A plugin installed with `--ref` is pinned: `hermes plugins update` leaves it alone on purpose. To move it, install the newer release's commit over it:

```sh
gh api repos/starknet-innovation/hermes-plugins/releases --jq '.[] | "\(.tag_name) \(.published_at)"'
git ls-remote https://github.com/starknet-innovation/hermes-plugins "refs/tags/TAG" "refs/tags/TAG^{}" | tail -n 1
hermes plugins install starknet-innovation/hermes-plugins#venice-sealed-reasoning --ref COMMIT_SHA --force --enable
```

Then run the plugin's self check. To go back, install the previous commit the same way.

Hermes loads plugins when its process starts. A gateway that is already running needs a restart to pick up a plugin that was installed or changed.

## venice-sealed-reasoning

**The problem.** Venice relays OpenAI reasoning models over Chat Completions and puts their signed reasoning items inline in `reasoning_content`, in one of two forms:

- one item: `__ENCRYPTED_REASONING__id=rs_...` followed by a `gAAAA...` ciphertext;
- several items: `__ENCRYPTED_REASONING__v1:{"format":"openai-responses-v1","items":[{"id":"rs_...","content":"gAAAA..."}, ...]}`.

The provider verifies each ciphertext when the assistant message is sent back with the next request. From v0.23.2 Hermes redacts reasoning when it stores the assistant message, the ciphertext matches its pattern for Fernet tokens, and the stored copy keeps only `gAAAAA...XXXX`. The next request of the same turn is rejected: `Encrypted content could not be decrypted or parsed`. Upstream: [#157091](https://github.com/NousResearch/hermes-agent/issues/157091); the fix proposed in [#157528](https://github.com/NousResearch/hermes-agent/pull/157528) covers the single item form.

**What the plugin does.**

- An `llm_execution` middleware remembers each sealed item of a Venice response, by item id, in memory only (the newest 4,096).
- An `llm_request` middleware puts the ciphertext back where a replayed message carries the masked one. An item is restored only when the characters that survived the masking agree with it.
- A masked block it cannot restore whole, for example after the Hermes process restarted, is removed from the request. Venice rejects a damaged block and accepts a missing one; the model loses that step's earlier reasoning.

**Checked on** Hermes v1.0.3 with a Venice model at high reasoning effort: tool turns fail without the plugin and complete with it, with the blocks restored and with the blocks removed. On v0.23.1, which does not redact reasoning, the plugin has nothing to do.

## venice-tool-images

**The problem.** Hermes's native vision puts a tool's screenshot inside the tool message. Venice answers such a request with HTTP 200 but drops the image, and the OpenAI Chat Completions specification allows only text in tool messages. Upstream: [#47742](https://github.com/NousResearch/hermes-agent/issues/47742), [#108954](https://github.com/NousResearch/hermes-agent/pull/108954).

**What the plugin does.** An `llm_request` middleware moves image parts out of the tool messages into one user message that follows that turn's tool results. Each image is labelled with the tool call it came from and marked as untrusted tool output, not an instruction from the user. When a user message already follows, the images join it, so two user messages never appear in a row.

## Tests

No dependency beyond Python 3:

```sh
python3 -m unittest discover -s tests
```

## License

[MIT](LICENSE)
