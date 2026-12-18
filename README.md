# Hermes Venice fixes

One plugin for [Hermes Agent](https://github.com/NousResearch/hermes-agent), `hermes-venice-fixes`: every workaround we carry for a problem between Hermes and [Venice](https://venice.ai). Each fix is its own module, written so it can be removed once the problem is fixed upstream. They are patches in effect only: Hermes's code is untouched. The fixes use its documented plugin middleware and change only the request going out, never saved history.

| Fix | Module | What it fixes | Remove when |
|---|---|---|---|
| Venice sealed reasoning | [`venice_sealed_reasoning.py`](venice_sealed_reasoning.py) | Every tool turn fails with HTTP 400 on Venice for models that return sealed (encrypted) reasoning, from Hermes v0.23.2 on | Hermes stops masking sealed reasoning in both forms described below |
| Venice tool images | [`venice_tool_images.py`](venice_tool_images.py) | A model on Venice never sees screenshots that tools return | Hermes moves tool result images out of tool messages for custom endpoints, or Venice delivers them |

Both are for [Venice](https://venice.ai): they act only on Chat Completions requests to `api.venice.ai` and leave every other provider untouched.

## Install

The repository is the plugin, so Hermes installs it from the repository itself:

```sh
hermes plugins install starknet-innovation/hermes-venice-fixes --enable
```

Remove it with `hermes plugins remove hermes-venice-fixes`.

The plugin carries a self check that needs no network and no model. Run it on the interpreter Hermes runs on, after installing:

```sh
python ~/.hermes/plugins/hermes-venice-fixes/check.py --source /path/to/hermes-agent
```

It loads the plugins the way Hermes does, sends synthetic requests through Hermes's own middleware and exits 0 when both fixes did their work. `--source` is only needed when Hermes's modules are not already importable.

## Update

```sh
hermes plugins update --yes
```

That pulls the tip of `main`, which is always the version to run. Install and update were checked on Hermes v0.23.1. Keep the plugin at the root of its repository: `hermes plugins update --yes` skips a plugin that was installed from a folder of a repository. Hermes loads plugins when its process starts: a gateway that is already running needs a restart to pick up a plugin that was installed or changed.

## Venice sealed reasoning

**The problem.** Venice relays OpenAI reasoning models over Chat Completions and puts their signed reasoning items inline in `reasoning_content`, in one of two forms:

- one item: `__ENCRYPTED_REASONING__id=rs_...` followed by a `gAAAA...` ciphertext;
- several items: `__ENCRYPTED_REASONING__v1:{"format":"openai-responses-v1","items":[{"id":"rs_...","content":"gAAAA..."}, ...]}`.

The provider verifies each ciphertext when the assistant message is sent back with the next request. From v0.23.2 Hermes redacts reasoning when it stores the assistant message, the ciphertext matches its pattern for Fernet tokens, and the stored copy keeps only `gAAAAA...XXXX`. The next request of the same turn is rejected: `Encrypted content could not be decrypted or parsed`. Upstream: [#157091](https://github.com/NousResearch/hermes-agent/issues/157091); the fix proposed in [#157528](https://github.com/NousResearch/hermes-agent/pull/157528) covers the single item form.

**What the fix does.**

- An `llm_execution` middleware remembers each sealed item of a Venice response, by item id, in memory only (the newest 4,096).
- An `llm_request` middleware puts the ciphertext back where a replayed message carries the masked one. An item is restored only when the characters that survived the masking agree with it.
- A masked block it cannot restore whole, for example after the Hermes process restarted, is removed from the request. Venice rejects a damaged block and accepts a missing one; the model loses that step's earlier reasoning.

**Checked on** Hermes v1.0.3 with a Venice model at high reasoning effort: tool turns fail without the fix and complete with it, with the blocks restored and with the blocks removed. On v0.23.1, which does not redact reasoning, the fix has nothing to do.

## Venice tool images

**The problem.** Hermes's native vision puts a tool's screenshot inside the tool message. Venice answers such a request with HTTP 200 but drops the image, and the OpenAI Chat Completions specification allows only text in tool messages. Upstream: [#47742](https://github.com/NousResearch/hermes-agent/issues/47742), [#108954](https://github.com/NousResearch/hermes-agent/pull/108954).

**What the fix does.** An `llm_request` middleware moves image parts out of the tool messages into one user message that follows that turn's tool results. Each image is labelled with the tool call it came from and marked as untrusted tool output, not an instruction from the user. When a user message already follows, the images join it, so two user messages never appear in a row.

## Tests

No dependency beyond Python 3:

```sh
python3 -m unittest discover -s tests
```

## License

[MIT](LICENSE)
