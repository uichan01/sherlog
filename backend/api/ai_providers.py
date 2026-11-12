"""Start-time AI provider injection (-193). The AI module owns provider code (-202/-203).

Contract for PROVIDER_MODULE: create_providers(connection: AiConnection) returns a dict with
any of proposal_provider/analysis_provider. It must not call the network; calls happen only
on an explicit user request through the existing APIs.
"""
import importlib
import logging
import os
from pathlib import Path

from parsing import debug_log

PROVIDER_MODULE = 'ai.toby.provider'
# -228: the Windows bundle ships tokenizer files here (app/tiktoken_cache) so nothing downloads after install
BUNDLED_TOKENIZERS = Path(__file__).resolve().parents[1] / 'tiktoken_cache'
PORTS = {'proposal_provider', 'analysis_provider'}
logger = logging.getLogger('sherlog.api')


def create_providers(connection, module=PROVIDER_MODULE):
    """No connection or an unusable AI module leaves AI requests at the existing 503."""
    if connection is None:
        return {}
    if BUNDLED_TOKENIZERS.is_dir():
        os.environ.setdefault('TIKTOKEN_CACHE_DIR', str(BUNDLED_TOKENIZERS))
    try:
        providers = dict(importlib.import_module(module).create_providers(connection))
        if not providers.keys() <= PORTS:
            raise ValueError('Unknown provider port.')
        return providers
    except Exception as error:
        debug_log.exception('ai_providers')
        # Never log provider text: it may echo the endpoint key. Non-AI analysis continues.
        logger.warning('AI provider unavailable (%s); AI requests stay unavailable.', type(error).__name__)
        return {}
