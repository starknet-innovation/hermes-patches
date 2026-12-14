"""Self check of an installed venice-tool-images, with no network or model call.

Run it on the interpreter Hermes runs on, inside the install to check:

    python check.py [--source HERMES_SOURCE_DIR]

It loads the plugins the way Hermes does and sends one synthetic Venice request through
Hermes's own llm_request chain. The image must leave the tool message and arrive in the
user message that follows. Exit 0 when it does.
"""
import sys

SOURCE = 'venice-tool-images'
VENICE = {'api_mode': 'chat_completions', 'base_url': 'https://api.venice.ai/api/v1', 'model': 'probe'}


def probe():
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
    sources, left, moved = probe()
    passed = SOURCE in sources and not left and moved
    print(f'{SOURCE}: {"ok" if passed else "FAILED"} (images left in tool messages: {len(left)}, moved: {moved})')
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
