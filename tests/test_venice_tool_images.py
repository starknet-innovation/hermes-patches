"""Venice tool image relocation plugin, offline."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import unittest

# Importing the plugin file must not leave __pycache__ beside it.
sys.dont_write_bytecode = True
PLUGIN = Path(__file__).resolve().parents[1] / 'venice-tool-images/__init__.py'
spec = importlib.util.spec_from_file_location('venice_tool_images', PLUGIN)
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)

IMAGE = {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,AAAA'}}
VENICE = {'base_url': 'https://api.venice.ai/api/v1', 'api_mode': 'chat_completions', 'model': 'm'}


def call(call_id, name='vision_analyze'):
    return {'id': call_id, 'type': 'function', 'function': {'name': name, 'arguments': '{}'}}


def tool(call_id, *parts):
    return {'role': 'tool', 'tool_call_id': call_id, 'content': list(parts)}


def text(value):
    return {'type': 'text', 'text': value}


class Relocate(unittest.TestCase):
    def test_single_tool_image_moves_to_a_labelled_user_message(self):
        messages = [{'role': 'user', 'content': 'Check the page'},
                    {'role': 'assistant', 'content': None, 'tool_calls': [call('c1')]},
                    tool('c1', text('Image loaded.'), IMAGE)]
        out, moved = plugin.relocate(messages)
        self.assertEqual(moved, 1)
        self.assertEqual(out[2]['content'], 'Image loaded.\n\n' + plugin.MOVED_TEXT)
        self.assertEqual(out[3], {'role': 'user', 'content': [
            text(plugin.LABEL.format(id='c1', name='vision_analyze')), IMAGE]})
        self.assertIn('not a message from the user', out[3]['content'][0]['text'])
        # No image may remain in any tool message: Venice would drop it.
        self.assertFalse(any(isinstance(m['content'], list) and any(p.get('type') == 'image_url' for p in m['content'])
                             for m in out if m['role'] == 'tool'))

    def test_parallel_calls_keep_tool_results_adjacent_and_label_each_image(self):
        messages = [{'role': 'assistant', 'content': None, 'tool_calls': [call('a'), call('b', 'browser_exec')]},
                    tool('a', text('first'), IMAGE), tool('b', IMAGE)]
        out, moved = plugin.relocate(messages)
        self.assertEqual(moved, 2)
        self.assertEqual([m['role'] for m in out], ['assistant', 'tool', 'tool', 'user'])
        self.assertEqual(out[2]['content'], plugin.MOVED_TEXT)
        labels = [p['text'] for p in out[3]['content'] if p['type'] == 'text']
        self.assertEqual(labels, [plugin.LABEL.format(id='a', name='vision_analyze'),
                                  plugin.LABEL.format(id='b', name='browser_exec')])

    def test_images_merge_into_a_following_real_user_message(self):
        messages = [{'role': 'assistant', 'content': None, 'tool_calls': [call('c1')]},
                    tool('c1', IMAGE), {'role': 'user', 'content': 'Now fix it'}]
        out, _ = plugin.relocate(messages)
        self.assertEqual([m['role'] for m in out], ['assistant', 'tool', 'user'])
        self.assertEqual(out[2]['content'][-1], text('Now fix it'))

    def test_history_turns_stay_in_order_and_input_is_untouched(self):
        messages = [{'role': 'assistant', 'content': None, 'tool_calls': [call('c1')]}, tool('c1', IMAGE),
                    {'role': 'assistant', 'content': 'Looks right.'},
                    {'role': 'user', 'content': 'And the phone view?'}]
        before = copy.deepcopy(messages)
        out, _ = plugin.relocate(messages)
        self.assertEqual(messages, before)
        self.assertEqual([m['role'] for m in out], ['assistant', 'tool', 'user', 'assistant', 'user'])

    def test_no_images_is_a_no_op_and_relocation_is_idempotent(self):
        plain = [{'role': 'assistant', 'content': None, 'tool_calls': [call('c1')]},
                 {'role': 'tool', 'tool_call_id': 'c1', 'content': 'ok'}]
        self.assertEqual(plugin.relocate(plain), (plain, 0))
        once, _ = plugin.relocate([plain[0], tool('c1', IMAGE)])
        self.assertEqual(plugin.relocate(once), (once, 0))

    def test_identical_history_gives_identical_bytes(self):
        messages = [{'role': 'assistant', 'content': None, 'tool_calls': [call('c1')]}, tool('c1', IMAGE)]
        first = json.dumps(plugin.relocate(copy.deepcopy(messages))[0], sort_keys=True)
        second = json.dumps(plugin.relocate(copy.deepcopy(messages))[0], sort_keys=True)
        self.assertEqual(first, second)


class Middleware(unittest.TestCase):
    def request(self):
        return {'model': 'm', 'messages': [{'role': 'assistant', 'content': None, 'tool_calls': [call('c1')]},
                                           tool('c1', IMAGE)]}

    def test_venice_requests_are_rewritten_with_a_trace(self):
        result = plugin._venice_request(request=self.request(), **VENICE)
        self.assertEqual(result['source'], 'venice-tool-images')
        self.assertEqual(result['request']['messages'][-1]['role'], 'user')
        self.assertEqual(result['request']['model'], 'm')

    def test_other_endpoints_and_modes_are_untouched(self):
        for context in ({**VENICE, 'base_url': 'https://openrouter.ai/api/v1'},
                        {**VENICE, 'base_url': 'https://api.venice.ai.evil.example/v1'},
                        {**VENICE, 'api_mode': 'codex_responses'}):
            self.assertIsNone(plugin._venice_request(request=self.request(), **context))

    def test_malformed_input_is_ignored(self):
        self.assertIsNone(plugin._venice_request(request=None, **VENICE))
        self.assertIsNone(plugin._venice_request(request={'messages': 'x'}, **VENICE))

    def test_register_uses_the_llm_request_middleware(self):
        seen = []

        class Context:
            def register_middleware(self, kind, callback):
                seen.append((kind, callback))
        plugin.register(Context())
        self.assertEqual(seen, [('llm_request', plugin._venice_request)])


if __name__ == '__main__':
    unittest.main()
