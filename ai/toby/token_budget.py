"""Shared offline-cache GPT-4o estimate, including standalone calls."""
from functools import lru_cache
from .failures import tokenizer_failure


@lru_cache(maxsize=1)
def encoding():
    import tiktoken
    return tiktoken.encoding_for_model('gpt-4o')


def estimate_tokens(model, messages):
    try:
        encoder = encoding()
        return 131 + sum(3 + sum(len(encoder.encode(value, disallowed_special=()))
                                for value in message.values()) for message in messages)
    except Exception as error:
        raise tokenizer_failure(error) from None
