"""Replay a Venice model's sealed reasoning byte for byte.

WORKAROUND: Venice relays OpenAI reasoning models over Chat Completions and puts
the signed reasoning items inline in ``reasoning_content``: ``__ENCRYPTED_REASONING__id=rs_...``
and a ``gAAAA...`` ciphertext for one item, ``__ENCRYPTED_REASONING__v1:{...}`` for
several. The provider verifies them when the message is replayed. From v0.23.2
Hermes redacts reasoning where it stores the assistant message, the ciphertext
matches its Fernet token pattern, and the replay carries ``gAAAAA...XXXX`` instead:
HTTP 400 on every tool turn (NousResearch/hermes-agent #157091; the fix in PR
#157528 covers the single item form only). This plugin patches nothing: an
llm_execution middleware remembers each sealed item Venice returns (memory only, by
item id) and an llm_request middleware puts them back in the outgoing request only,
never in saved history. A masked block it cannot restore whole (another process, a
restart) is removed: Venice rejects a damaged block and accepts a missing one.
Measured without it on v0.23.2 and v1.0.3: HTTP 400 on six of six and three of
three tool turns (2026-12-13 and 2026-12-14). Recheck when llm_execution
middleware, the response's ``reasoning_content`` or Venice's marker format changes.
Request dumps are no oracle for this: from v1.0.3 Hermes redacts its
HERMES_DUMP_REQUESTS files too.
Remove when: #157091 is closed by a release whose fix covers the JSON envelope
too, or no agent uses a model with sealed reasoning.
"""
from collections import OrderedDict
import logging
import re
import threading
from urllib.parse import urlparse

logger = logging.getLogger(__name__)
SOURCE = 'venice-sealed-reasoning'
VENICE_HOST = 'api.venice.ai'
MARKER = '__ENCRYPTED_REASONING__'
_ID = r'rs_[A-Za-z0-9_-]+'
_CHAR = r'[A-Za-z0-9_=+/-]'
# Between an item's id and its ciphertext: whitespace in the single item form, JSON in the envelope.
_GAP = r'(?:\s+|"\s*,\s*"content"\s*:\s*")'
# Venice writes one item as ``id=rs_...`` and a ciphertext line, several as a JSON envelope.
BLOCK = re.compile(r'__ENCRYPTED_REASONING__(?:id=' + _ID + r'\s*\S+|v1:\{.*?\]\})', re.S)
# An item as the provider sent it; a masked ciphertext is too short to match.
SEALED = re.compile('(' + _ID + ')' + _GAP + '(gAAAA' + _CHAR + '{20,})')
# The same item after Hermes's redaction: six leading and four trailing characters survive.
MASKED = re.compile('((' + _ID + ')' + _GAP + ')(gAAAA' + _CHAR + r'{0,8})\.\.\.(' + _CHAR + '{0,8})')
# A masked ciphertext in a form BLOCK does not know: everything from the marker on goes.
UNKNOWN = re.compile(r'__ENCRYPTED_REASONING__.*?gAAAA' + _CHAR + r'{0,8}\.\.\..*', re.S)
FIELDS = ('reasoning_content', 'reasoning')
# One item is about 3 KiB and every tool call of a session replays all earlier ones.
LIMIT = 4096
_sealed = OrderedDict()
_lock = threading.Lock()


def remember(text):
    """Keep every sealed item in text; return how many it holds."""
    if not isinstance(text, str) or MARKER not in text:
        return 0
    found = [item for block in BLOCK.findall(text) for item in SEALED.findall(block)]
    with _lock:
        for item, token in found:
            _sealed[item] = token
            _sealed.move_to_end(item)
        while len(_sealed) > LIMIT:
            _sealed.popitem(last=False)
    return len(found)


def restore(text):
    """Return (text, restored, dropped): each masked block restored whole, or removed."""
    counts = [0, 0]

    def repair_block(block):
        missing = []

        def put_back(match):
            with _lock:
                token = _sealed.get(match.group(2))
            # The surviving ends must agree, or this is not the item that was masked.
            if token and token.startswith(match.group(3)) and token.endswith(match.group(4)):
                return match.group(1) + token
            missing.append(match.group(2))
            return match.group(0)

        repaired, masked = MASKED.subn(put_back, block.group(0))
        if missing:
            # The provider rejects a block with one damaged item, so the whole block goes.
            counts[1] += 1
            return ''
        counts[0] += bool(masked)
        return repaired

    text = BLOCK.sub(repair_block, text)
    text, unknown = UNKNOWN.subn('', text)
    counts[1] += unknown
    return text, counts[0], counts[1]


def _field(holder, name):
    return holder.get(name) if isinstance(holder, dict) else getattr(holder, name, None)


def _texts(message):
    """Every reasoning string of a response or stored message."""
    for name in FIELDS:
        value = _field(message, name)
        if isinstance(value, str):
            yield value
    details = _field(message, 'reasoning_details')
    for detail in details if isinstance(details, list) else []:
        value = _field(detail, 'text')
        if isinstance(value, str):
            yield value


def repair(messages):
    """Return (messages, restored, dropped). Pure: the input list and its messages are never mutated."""
    out, restored, dropped = [], 0, 0
    for message in messages:
        if not (isinstance(message, dict) and message.get('role') == 'assistant'
                and any(MARKER in text for text in _texts(message))):
            out.append(message)
            continue
        message = dict(message)
        for name in FIELDS:
            value = message.get(name)
            if isinstance(value, str) and MARKER in value:
                value, done, gone = restore(value)
                restored, dropped = restored + done, dropped + gone
                if value.strip():
                    message[name] = value
                else:
                    del message[name]
        details = message.get('reasoning_details')
        if isinstance(details, list):
            kept = []
            for detail in details:
                value = detail.get('text') if isinstance(detail, dict) else None
                if isinstance(value, str) and MARKER in value:
                    value, done, gone = restore(value)
                    restored, dropped = restored + done, dropped + gone
                    if not value.strip():
                        continue
                    detail = {**detail, 'text': value}
                kept.append(detail)
            message['reasoning_details'] = kept
        out.append(message)
    return out, restored, dropped


def _is_venice(context):
    if context.get('api_mode') != 'chat_completions':
        return False
    try:
        return urlparse(str(context.get('base_url') or '')).hostname == VENICE_HOST
    except ValueError:
        return False


def _venice_request(**context):
    request = context.get('request')
    messages = request.get('messages') if isinstance(request, dict) else None
    if not isinstance(messages, list) or not _is_venice(context):
        return None
    repaired, restored, dropped = repair(messages)
    if not (restored or dropped):
        return None
    logger.info('%s: restored %d and dropped %d sealed reasoning block(s) for %s',
                SOURCE, restored, dropped, context.get('model'))
    return {'request': {**request, 'messages': repaired}, 'source': SOURCE,
            'reason': f'restored {restored} and dropped {dropped} sealed reasoning block(s)'}


def _venice_execution(**context):
    response = context['next_call']()
    if _is_venice(context):
        choices = _field(response, 'choices')
        for choice in choices if isinstance(choices, list) else []:
            for text in _texts(_field(choice, 'message')):
                remember(text)
    return response


def register(ctx):
    ctx.register_middleware('llm_request', _venice_request)
    ctx.register_middleware('llm_execution', _venice_execution)
