"""Factory for the desktop backend's private AI connection bootstrap.

No LLM or tokenizer download happens at startup. The known-model tokenizer is
loaded on the first explicit analysis; offline deployments must cache it first.
Other model families require their own matching tokenizer before enabling AI.
"""
from functools import lru_cache

import tiktoken

from api.toby_provider import TobyProvider
from ai.toby.profile_staged import StagedProfileProposalProvider


def create_providers(connection):
    # Do not silently count an arbitrary private model as GPT-4o.
    if not (connection.model == 'gpt-4o' or connection.model.startswith('gpt-4o-')):
        raise ValueError('Configure a matching tokenizer for this model family.')
    encoding_name = tiktoken.encoding_name_for_model(connection.model)

    @lru_cache(maxsize=1)
    def encoding():
        return tiktoken.get_encoding(encoding_name)

    def count(model, messages):
        if model != connection.model:
            raise ValueError('Tokenizer model mismatch')
        # Same tokenizer and 128-token framing reserve as the verified local runs.
        encoder = encoding()
        return 131 + sum(3 + sum(len(encoder.encode(value, disallowed_special=()))
                                for value in message.values()) for message in messages)

    return {'proposal_provider': StagedProfileProposalProvider(connection, count),
        'analysis_provider': TobyProvider(base_url=connection.base_url, model=connection.model,
        api_key=connection.api_key, count_tokens=count,
        tokenizer_version=f'tiktoken-{tiktoken.__version__}-{encoding_name}-chat-plus-128', rounds=5)}
