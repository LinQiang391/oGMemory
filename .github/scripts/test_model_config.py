import os
import unittest
from unittest.mock import Mock, patch

import locomo_gate
from model_config import matches_model_gate


SETTINGS = {
    'LLM_BASE_URL': 'https://api.jemmy.icu/v1',
    'LLM_MODEL': 'deepseek-v4.1-flash-1214',
    'LLM_API_KEY': 'llm-test-value',
    'EMBEDDING_BASE_URL': 'https://api.siliconflow.cn/v1',
    'EMBEDDING_MODEL': 'BAAI/bge-m3',
    'EMBEDDING_API_KEY': 'embedding-test-value',
}


def response(payload, status=200):
    result = Mock(status_code=status)
    result.json.return_value = payload
    return result


@patch.dict(os.environ, SETTINGS)
class ModelTests(unittest.TestCase):
    @patch.object(locomo_gate.requests, 'post')
    def test_preflight_only_uses_separate_credentials(self, post):
        post.side_effect = [response({'choices': [{'message': {'content': 'OK'}}]}),
                            response({'data': [{'embedding': [0.25] * 1024}]})]
        with patch('sys.argv', ['locomo_gate.py', '--preflight-only']), patch.object(locomo_gate, 'docker') as docker:
            locomo_gate.main()
            docker.assert_not_called()
        llm, embedding = post.call_args_list
        for call, role, route in ((llm, 'LLM', '/chat/completions'), (embedding, 'EMBEDDING', '/embeddings')):
            self.assertEqual(call.args[0], SETTINGS[role + '_BASE_URL'] + route)
            self.assertEqual(call.kwargs['headers']['Authorization'], 'Bearer ' + SETTINGS[role + '_API_KEY'])
            self.assertEqual(call.kwargs['json']['model'], SETTINGS[role + '_MODEL'])
            self.assertFalse(call.kwargs['allow_redirects'])

    @patch.object(locomo_gate.requests, 'post')
    def test_invalid_settings_block_both_requests(self, post):
        for name, value in [('LLM_BASE_URL', SETTINGS['EMBEDDING_BASE_URL']),
                            ('EMBEDDING_BASE_URL', 'https://embedding.jemmy.icu/v1'),
                            ('EMBEDDING_MODEL', 'Pro/BAAI/bge-m3'),
                            ('LLM_MODEL', 'unknown'), ('EMBEDDING_API_KEY', '')]:
            with self.subTest(name=name), patch.dict(os.environ, {name: value}):
                with self.assertRaisesRegex(RuntimeError, name):
                    locomo_gate.require_models()
        post.assert_not_called()

    @patch.object(locomo_gate.requests, 'post')
    def test_reports_both_errors_without_response_bodies(self, post):
        post.side_effect = [response({'error': 'sensitive details'}, 401),
                            response({'data': [{'embedding': [0.1] * 512}]})]
        with self.assertRaisesRegex(RuntimeError, 'LLM.*401.*Embedding.*1024') as error:
            locomo_gate.require_models()
        self.assertNotIn('sensitive details', str(error.exception))

    def test_release_requires_matching_models_and_dimensions(self):
        gate = {'llm_model': SETTINGS['LLM_MODEL'], 'judge_model': SETTINGS['LLM_MODEL'],
                'embedding_model': SETTINGS['EMBEDDING_MODEL'], 'embedding_dimension': 1024}
        self.assertTrue(matches_model_gate(gate))
        for field in gate:
            with self.subTest(field=field):
                self.assertFalse(matches_model_gate({**gate, field: None}))
