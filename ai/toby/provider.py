"""Factory for the desktop backend's private AI connection bootstrap.

No LLM or tokenizer download happens at startup. The GPT-4o tokenizer is
loaded on the first explicit analysis; offline deployments must cache it first.
For other models this is an estimate, not an exact server token count.
"""
from functools import lru_cache

import tiktoken

from api.toby_provider import TobyProvider
from ai.toby.profile_staged import StagedProfileProposalProvider
from ai.toby.failures import tokenizer_failure


def create_providers(connection):
    # Keep the existing GPT-4o budget estimate for OpenAI-compatible private
    # models until the server supplies a model-specific tokenizer or token API.
    encoding_name = tiktoken.encoding_name_for_model('gpt-4o')

    @lru_cache(maxsize=1)
    def encoding():
        try:
            return tiktoken.get_encoding(encoding_name)
        except Exception as error:
            raise tokenizer_failure(error) from None

    def count(model, messages):
        if model != connection.model:
            raise ValueError('Tokenizer model mismatch')
        # Same GPT-4o estimate and 128-token framing reserve as the local runs.
        encoder = encoding()
        return 131 + sum(3 + sum(len(encoder.encode(value, disallowed_special=()))
                                for value in message.values()) for message in messages)

    return {'proposal_provider': StagedProfileProposalProvider(connection, count),
        'analysis_provider': TobyProvider(base_url=connection.base_url, model=connection.model,
        api_key=connection.api_key, count_tokens=count,
        tokenizer_version=f'tiktoken-{tiktoken.__version__}-{encoding_name}-chat-plus-128', rounds=10)}
