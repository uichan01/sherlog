"""Local HTTP entry point. Business APIs are added by their owning tasks."""

from api.app import create_app
from api.config import LocalConfig

__all__ = ['LocalConfig', 'create_app']
