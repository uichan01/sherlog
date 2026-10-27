"""python -m api: bootstrap JSON from stdin, ready JSON on stdout."""
import asyncio
import json
import logging
import socket
import sys

import uvicorn

from api.app import create_app
from api.config import LocalConfig


class LocalServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if self.started:
            print(json.dumps({'type': 'ready', 'port': sockets[0].getsockname()[1]}), flush=True)


async def serve(config: LocalConfig):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen(128)
        server = LocalServer(uvicorn.Config(create_app(config), host='127.0.0.1', port=0,
                                           access_log=False, proxy_headers=False, log_level='warning'))
        await server.serve(sockets=[listener])


def main():
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s %(message)s', stream=sys.stderr)
    try:
        bootstrap = sys.stdin.buffer.readline(4097)
        if len(bootstrap) > 4096 or not bootstrap.endswith(b'\n'):
            raise ValueError('Invalid bootstrap frame.')
        data = json.loads(bootstrap)
        if not isinstance(data, dict) or set(data) != {'session'}:
            raise ValueError('Invalid bootstrap fields.')
        config = LocalConfig(session_token=data['session'])
    except (ValueError, KeyError, TypeError):
        print('SHERLOG bootstrap rejected.', file=sys.stderr)
        return 2
    try:
        asyncio.run(serve(config))
    except Exception:
        print('SHERLOG startup failed.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
