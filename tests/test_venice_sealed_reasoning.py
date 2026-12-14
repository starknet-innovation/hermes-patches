"""Venice sealed reasoning replay plugin, offline."""
import copy
import importlib.util
from pathlib import Path
import sys
import types
import unittest

# Importing the plugin file must not leave __pycache__ beside it.
sys.dont_write_bytecode = True
PLUGIN = Path(__file__).resolve().parents[1] / 'venice-sealed-reasoning/__init__.py'
spec = importlib.util.spec_from_file_location('venice_sealed_reasoning', PLUGIN)
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)

VENICE = {'base_url': 'https://api.venice.ai/api/v1', 'api_mode': 'chat_completions', 'model': 'm'}
THOUGHT = 'Planning the next tool call.'


def token(seed='Zm9vYmFy-_', tail='WXYZ'):
    return 'gAAAAA' + seed * 240 + tail


def sealed(item='rs_0abc123', value=None):
    return f'__ENCRYPTED_REASONING__id={item}\n{value or token()}'


def masked(item='rs_0abc123', value=None):
    """The block as Hermes's redaction leaves it: six leading and four trailing characters."""
    value = value or token()
    return f'__ENCRYPTED_REASONING__id={item}\n{value[:6]}...{value[-4:]}'


def envelope(items, mask=False):
    """Several items in Venice's JSON form; mask=True leaves each ciphertext as the redaction does."""
    body = ','.join('{"id":"%s","content":"%s"}' % (item, f'{value[:6]}...{value[-4:]}' if mask else value)
                    for item, value in items)
    return '__ENCRYPTED_REASONING__v1:{"format":"openai-responses-v1","items":[' + body + ']}'


def assistant(reasoning, **extra):
    return {'role': 'assistant', 'content': None, 'reasoning_content': reasoning, **extra}


def response(reasoning):
    message = types.SimpleNamespace(role='assistant', content=None, reasoning_content=reasoning)
    return types.SimpleNamespace(choices=[types.SimpleNamespace(message=message)])


class Blocks(unittest.TestCase):
    def setUp(self):
        plugin._sealed.clear()

    def test_a_remembered_block_is_restored_byte_for_byte(self):
        self.assertEqual(plugin.remember(f'{THOUGHT}\n\n{sealed()}'), 1)
        out, restored, dropped = plugin.repair([assistant(f'{THOUGHT}\n\n{masked()}')])
        self.assertEqual((restored, dropped), (1, 0))
        self.assertEqual(out[0]['reasoning_content'], f'{THOUGHT}\n\n{sealed()}')

    def test_an_unknown_masked_block_is_dropped_and_readable_text_kept(self):
        out, restored, dropped = plugin.repair([assistant(f'{THOUGHT}\n\n{masked()}'), assistant(masked())])
        self.assertEqual((restored, dropped), (0, 2))
        self.assertEqual(out[0]['reasoning_content'], f'{THOUGHT}\n\n')
        self.assertNotIn('reasoning_content', out[1])

    def test_a_block_whose_surviving_ends_differ_is_dropped_not_restored(self):
        plugin.remember(sealed(value=token(tail='AAAA')))
        out, restored, dropped = plugin.repair([assistant(masked(value=token(tail='WXYZ')))])
        self.assertEqual((restored, dropped), (0, 1))
        self.assertNotIn('reasoning_content', out[0])

    def test_an_intact_block_and_plain_reasoning_are_untouched(self):
        messages = [assistant(f'{THOUGHT}\n\n{sealed()}'), assistant(THOUGHT),
                    {'role': 'user', 'content': masked()},
                    assistant('The relay writes __ENCRYPTED_REASONING__ blocks.')]
        out, restored, dropped = plugin.repair(messages)
        self.assertEqual((out, restored, dropped), (messages, 0, 0))

    def test_a_masked_block_is_never_remembered(self):
        self.assertEqual(plugin.remember(masked()), 0)
        self.assertEqual(plugin.remember('gAAAAA' + 'x' * 400), 0)
        self.assertFalse(plugin._sealed)

    def test_several_blocks_and_reasoning_details_are_handled(self):
        first, second = token('Zm9v-_YmFy'), token('YmFyZm9v-_', 'QRST')
        plugin.remember(sealed('rs_1', first) + '\n' + sealed('rs_2', second))
        message = assistant(masked('rs_1', first) + '\n' + masked('rs_2', second),
                            reasoning_details=[{'type': 'reasoning.text', 'text': masked('rs_2', second)},
                                               {'type': 'reasoning.text', 'text': masked('rs_9')},
                                               {'type': 'reasoning.encrypted', 'data': 'opaque'}])
        out, restored, dropped = plugin.repair([message])
        self.assertEqual((restored, dropped), (3, 1))
        self.assertEqual(out[0]['reasoning_content'], sealed('rs_1', first) + '\n' + sealed('rs_2', second))
        self.assertEqual(out[0]['reasoning_details'], [{'type': 'reasoning.text', 'text': sealed('rs_2', second)},
                                                       {'type': 'reasoning.encrypted', 'data': 'opaque'}])

    def test_an_envelope_of_several_items_is_restored_byte_for_byte(self):
        items = [('rs_1', token('Zm9v-_YmFy')), ('rs_2', token('YmFyZm9v-_', 'QR=='))]
        self.assertEqual(plugin.remember(f'{THOUGHT}\n\n{envelope(items)}'), 2)
        out, restored, dropped = plugin.repair([assistant(f'{THOUGHT}\n\n{envelope(items, mask=True)}')])
        self.assertEqual((restored, dropped), (1, 0))
        self.assertEqual(out[0]['reasoning_content'], f'{THOUGHT}\n\n{envelope(items)}')

    def test_an_envelope_with_one_unknown_item_is_dropped_whole(self):
        items = [('rs_1', token('Zm9v-_YmFy')), ('rs_2', token('YmFyZm9v-_', 'QR=='))]
        plugin.remember(envelope(items[:1]))
        out, restored, dropped = plugin.repair([assistant(f'{THOUGHT}\n\n{envelope(items, mask=True)}'),
                                                assistant(envelope(items, mask=True))])
        self.assertEqual((restored, dropped), (0, 2))
        self.assertEqual(out[0]['reasoning_content'], f'{THOUGHT}\n\n')
        self.assertNotIn('reasoning_content', out[1])

    def test_a_masked_block_in_an_unknown_form_is_dropped_from_the_marker_on(self):
        out, restored, dropped = plugin.repair([assistant(f'{THOUGHT}\n\n__ENCRYPTED_REASONING__v2|rs_1|gAAAAA...WXYZ|end')])
        self.assertEqual((restored, dropped), (0, 1))
        self.assertEqual(out[0]['reasoning_content'], f'{THOUGHT}\n\n')

    def test_the_input_is_not_mutated(self):
        plugin.remember(sealed())
        messages = [assistant(masked(), reasoning_details=[{'type': 'reasoning.text', 'text': masked()}])]
        before = copy.deepcopy(messages)
        plugin.repair(messages)
        self.assertEqual(messages, before)

    def test_the_oldest_blocks_leave_when_the_limit_is_reached(self):
        for index in range(plugin.LIMIT + 2):
            plugin.remember(sealed(f'rs_{index}'))
        self.assertEqual(len(plugin._sealed), plugin.LIMIT)
        self.assertNotIn('rs_0', plugin._sealed)
        self.assertIn(f'rs_{plugin.LIMIT + 1}', plugin._sealed)


class Middleware(unittest.TestCase):
    def setUp(self):
        plugin._sealed.clear()

    def request(self):
        return {'model': 'm', 'messages': [{'role': 'user', 'content': 'go'}, assistant(masked())]}

    def test_a_response_is_remembered_and_returned_unchanged(self):
        reply = response(f'{THOUGHT}\n\n{sealed()}')
        self.assertIs(plugin._venice_execution(next_call=lambda: reply, request={}, **VENICE), reply)
        result = plugin._venice_request(request=self.request(), **VENICE)
        self.assertEqual(result['source'], 'venice-sealed-reasoning')
        self.assertEqual(result['request']['messages'][1]['reasoning_content'], sealed())
        self.assertEqual(result['request']['model'], 'm')

    def test_a_dict_response_is_remembered_too(self):
        reply = {'choices': [{'message': {'reasoning_content': sealed()}}]}
        plugin._venice_execution(next_call=lambda: reply, request={}, **VENICE)
        self.assertIn('rs_0abc123', plugin._sealed)

    def test_a_response_without_choices_passes_through(self):
        for reply in (None, 'text', types.SimpleNamespace(choices=None), types.SimpleNamespace(choices=[None])):
            self.assertIs(plugin._venice_execution(next_call=lambda reply=reply: reply, request={}, **VENICE), reply)

    def test_a_provider_error_passes_through(self):
        def fail():
            raise RuntimeError('provider')
        with self.assertRaises(RuntimeError):
            plugin._venice_execution(next_call=fail, request={}, **VENICE)

    def test_other_endpoints_and_modes_are_untouched(self):
        for context in ({**VENICE, 'base_url': 'https://openrouter.ai/api/v1'},
                        {**VENICE, 'base_url': 'https://api.venice.ai.evil.example/v1'},
                        {**VENICE, 'api_mode': 'codex_responses'}):
            self.assertIsNone(plugin._venice_request(request=self.request(), **context))
            plugin._venice_execution(next_call=lambda: response(sealed()), request={}, **context)
            self.assertFalse(plugin._sealed)

    def test_a_request_with_nothing_masked_is_left_alone(self):
        request = {'model': 'm', 'messages': [assistant(sealed()), assistant(THOUGHT)]}
        self.assertIsNone(plugin._venice_request(request=request, **VENICE))

    def test_malformed_input_is_ignored(self):
        self.assertIsNone(plugin._venice_request(request=None, **VENICE))
        self.assertIsNone(plugin._venice_request(request={'messages': 'x'}, **VENICE))

    def test_register_uses_both_middlewares(self):
        seen = []

        class Context:
            def register_middleware(self, kind, callback):
                seen.append((kind, callback))
        plugin.register(Context())
        self.assertEqual(seen, [('llm_request', plugin._venice_request),
                                ('llm_execution', plugin._venice_execution)])


if __name__ == '__main__':
    unittest.main()
