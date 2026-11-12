"""Offline o200k_base for the tiktoken version shipped on Windows 7."""
from base64 import b64decode
from hashlib import sha1, sha256
from pathlib import Path

O200K_URL = 'https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken'
O200K_SHA256 = '446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d'
# tiktoken 0.7+ o200k_base split pattern (tiktoken_ext/openai_public.py), verbatim
O200K_PATTERN = '|'.join([
    r"""[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]*[\p{Ll}\p{Lm}\p{Lo}\p{M}]+(?i:'s|'t|'re|'ve|'m|'ll|'d)?""",
    r"""[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]+[\p{Ll}\p{Lm}\p{Lo}\p{M}]*(?i:'s|'t|'re|'ve|'m|'ll|'d)?""",
    r"""\p{N}{1,3}""",
    r""" ?[^\s\p{L}\p{N}]+[\r\n/]*""",
    r"""\s*[\r\n]+""",
    r"""\s+(?!\S)""",
    r"""\s+""",
])

def read_o200k(cache_dir):
    cached = Path(cache_dir) / sha1(O200K_URL.encode()).hexdigest()
    data = cached.read_bytes()
    if sha256(data).hexdigest() != O200K_SHA256:
        raise ValueError('Invalid bundled tokenizer digest.')
    return data


def legacy_o200k(cache_dir):
    import tiktoken

    data = read_o200k(cache_dir)
    ranks = {b64decode(token): int(rank) for token, rank in (line.split() for line in data.splitlines() if line)}
    return tiktoken.Encoding(name='o200k_base', pat_str=O200K_PATTERN, mergeable_ranks=ranks,
                            special_tokens={'<|endoftext|>': 199999, '<|endofprompt|>': 200018})
