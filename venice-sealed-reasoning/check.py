"""Self check of an installed venice-sealed-reasoning, with no network or model call.

Run it on the interpreter Hermes runs on, inside the install to check:

    python check.py [--source HERMES_SOURCE_DIR]

It loads the plugins the way Hermes does and sends synthetic Venice responses and their
replay through Hermes's own redaction and middleware chains. The sealed blocks this
Hermes masks must leave restored, in both forms Venice writes. Exit 0 when they do.
"""
import sys
from types import SimpleNamespace

SOURCE = 'venice-sealed-reasoning'
VENICE = {'api_mode': 'chat_completions', 'base_url': 'https://api.venice.ai/api/v1', 'model': 'probe'}


def probe():
    """Return (sources, masked, whole): the plugins that rewrote the replay, whether this
    Hermes masked the stored blocks, and whether the replay carried them whole."""
    from hermes_cli.middleware import apply_llm_request_middleware, run_llm_execution_middleware
    from hermes_cli.plugins import discover_plugins
    try:
        from agent.reasoning_summaries import redact_reasoning_fields
    except ImportError:  # before v0.23.2 Hermes stores reasoning whole
        def redact_reasoning_fields(message):
            return None
    discover_plugins()
    first, second = 'gAAAAA' + 'Zm9vYmFy-_' * 240, 'gAAAAA' + 'YmFyZm9v-_' * 240 + 'QR=='
    blocks = ['__ENCRYPTED_REASONING__id=rs_probe1\n' + first,
              '__ENCRYPTED_REASONING__v1:{"format":"openai-responses-v1","items":[{"id":"rs_probe2","content":"'
              + first + '"},{"id":"rs_probe3","content":"' + second + '"}]}']
    stored = []
    for block in blocks:
        reply = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(reasoning_content=block))])
        run_llm_execution_middleware({'model': 'probe', 'messages': []}, lambda request: reply, **VENICE)
        # Store the message as this Hermes does.
        stored.append({'role': 'assistant', 'content': None, 'reasoning_content': block})
        redact_reasoning_fields(stored[-1])
    masked = [message['reasoning_content'] for message in stored] != blocks
    result = apply_llm_request_middleware({'model': 'probe', 'messages': stored}, **VENICE)
    replayed = [message.get('reasoning_content') for message in result.payload['messages']]
    return [entry.get('source') for entry in result.trace], masked, replayed == blocks


def main(argv):
    if argv[:1] == ['--source'] and len(argv) == 2:
        sys.path.insert(0, argv[1])
    elif argv:
        print('usage: check.py [--source HERMES_SOURCE_DIR]', file=sys.stderr)
        return 2
    sources, masked, whole = probe()
    passed = whole and (not masked or SOURCE in sources)
    print(f'{SOURCE}: {"ok" if passed else "FAILED"} (masked by this Hermes: {masked}, replayed whole: {whole})')
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
