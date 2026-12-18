"""Self check of an installed hermes-venice-fixes, with no network or model call.

Run it on the interpreter Hermes runs on, inside the install to check:

    python check.py [--source HERMES_SOURCE_DIR]

It loads the plugins the way Hermes does and sends synthetic Venice traffic through
Hermes's own redaction and middleware chains, once per fix. The sealed blocks this Hermes
masks must leave restored, in both forms Venice writes, and a tool result's image must
leave in a user message. Exit 0 when both hold.
"""
import sys
from types import SimpleNamespace

VENICE = {'api_mode': 'chat_completions', 'base_url': 'https://api.venice.ai/api/v1', 'model': 'probe'}


def venice_sealed_reasoning():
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


def venice_tool_images():
    """Return (sources, left, moved): the plugins that rewrote the request, the image parts
    still inside tool messages, and whether the image reached the last user message."""
    from hermes_cli.middleware import apply_llm_request_middleware
    from hermes_cli.plugins import discover_plugins
    discover_plugins()
    image = {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,iVBORw0KGgo='}}
    call = {'id': 'call_probe', 'type': 'function', 'function': {'name': 'browser_exec', 'arguments': '{}'}}
    request = {'model': 'probe', 'messages': [
        {'role': 'user', 'content': 'probe'},
        {'role': 'assistant', 'content': None, 'tool_calls': [call]},
        {'role': 'tool', 'tool_call_id': 'call_probe', 'content': [{'type': 'text', 'text': 'shot'}, image]}]}
    result = apply_llm_request_middleware(request, **VENICE)
    messages = result.payload['messages']
    left = [part for message in messages if message.get('role') == 'tool'
            for part in (message['content'] if isinstance(message.get('content'), list) else [])
            if part.get('type') == 'image_url']
    moved = messages[-1].get('role') == 'user' and image in messages[-1].get('content', [])
    return [entry.get('source') for entry in result.trace], left, moved


def main(argv):
    if argv[:1] == ['--source'] and len(argv) == 2:
        sys.path.insert(0, argv[1])
    elif argv:
        print('usage: check.py [--source HERMES_SOURCE_DIR]', file=sys.stderr)
        return 2
    sources, masked, whole = venice_sealed_reasoning()
    sealed = whole and (not masked or 'venice-sealed-reasoning' in sources)
    print(f'venice sealed reasoning: {"ok" if sealed else "FAILED"} (masked by this Hermes: {masked}, replayed whole: {whole})')
    sources, left, moved = venice_tool_images()
    images = 'venice-tool-images' in sources and not left and moved
    print(f'venice tool images: {"ok" if images else "FAILED"} (images left in tool messages: {len(left)}, moved: {moved})')
    return 0 if sealed and images else 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
