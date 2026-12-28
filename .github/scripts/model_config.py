"""Model settings shared by the CI preflight, LoCoMo and release checks."""

import os


# Only send each credential to its intended OpenAI-compatible endpoint.
APPROVED_MODELS = {
    'LLM': {'deepseek-v4.1-flash-1214': 'https://api.jemmy.icu/v1'},
    'EMBEDDING': {'BAAI/bge-m3': 'https://api.siliconflow.cn/v1'},
}


def model_environment():
    settings = {}
    for role, models in APPROVED_MODELS.items():
        model, url = role + '_MODEL', role + '_BASE_URL'
        settings[model] = os.environ.get(model, '')
        settings[url] = os.environ.get(url, '').rstrip('/')
        if models.get(settings[model]) != settings[url]:
            raise RuntimeError(f'Check {model} and {url}: unapproved model or endpoint')
    return settings


def matches_model_gate(gate):
    settings = model_environment()
    return (gate.get('llm_model') == gate.get('judge_model') == settings['LLM_MODEL']
            and gate.get('embedding_model') == settings['EMBEDDING_MODEL']
            and gate.get('embedding_dimension') == 1024)
