"""Factory for the desktop backend's private AI connection bootstrap.

No LLM or tokenizer download happens at startup. The GPT-4o tokenizer is
loaded on the first explicit analysis; offline deployments must cache it first.
For other models this is an estimate, not an exact server token count.
"""
from importlib.metadata import version

import tiktoken

from api.toby_provider import TobyProvider
from ai.toby.profile_staged import StagedProfileProposalProvider
from ai.toby.token_budget import estimate_tokens


def create_providers(connection):
    # Keep the existing GPT-4o budget estimate for OpenAI-compatible private
    # models until the server supplies a model-specific tokenizer or token API.
    try:
        encoding_name = tiktoken.encoding_name_for_model('gpt-4o')
    except KeyError:
        encoding_name = 'o200k_base'  # Windows 7 bundle loads the offline definition on demand.
    tokenizer_version = getattr(tiktoken, '__version__', None) or version('tiktoken')

    def count(model, messages):
        if model != connection.model:
            raise ValueError('Tokenizer model mismatch')
        return estimate_tokens(model, messages)

    return {'proposal_provider': StagedProfileProposalProvider(connection, count),
        'analysis_provider': TobyProvider(base_url=connection.base_url, model=connection.model,
        api_key=connection.api_key, count_tokens=count,
        tokenizer_version=f'tiktoken-{tokenizer_version}-{encoding_name}-chat-plus-128', rounds=10)}
