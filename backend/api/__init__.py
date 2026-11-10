"""Local HTTP entry point. Business APIs are added by their owning tasks."""

__all__ = ['LocalConfig', 'create_app']


def __getattr__(name):
    # Lazy so worker processes importing api.catalog_worker etc. skip loading the FastAPI app.
    if name == 'create_app':
        from api.app import create_app
        return create_app
    if name == 'LocalConfig':
        from api.config import LocalConfig
        return LocalConfig
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')
