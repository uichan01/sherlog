"""Shared offline-cache GPT-4o estimate, including standalone calls."""
from functools import lru_cache
from os import environ
from .failures import TobyFailure


@lru_cache(maxsize=1)
def encoding():
    import tiktoken
    try:
        return tiktoken.encoding_for_model('gpt-4o')
    except KeyError:
        from .legacy_tokenizer import legacy_o200k
        return legacy_o200k(environ['TIKTOKEN_CACHE_DIR'])


def estimate_tokens(model, messages):
    try:
        encoder = encoding()
        return 131 + sum(3 + sum(len(encoder.encode(value, disallowed_special=()))
                                for value in message.values()) for message in messages)
    except Exception:
        raise TobyFailure('AI_TOKENIZER_FAILED') from None
