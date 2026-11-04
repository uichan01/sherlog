"""Request-local evidence exchange; no regex executes outside the DATA worker."""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib

_active=ContextVar('profile_verified_process_rules',default=None)


@contextmanager
def generation_session():
    token=_active.set({})
    try:yield
    finally:_active.reset(token)


def publish(items):
    pool=_active.get()
    if pool is None:return
    for item in items:
        signature=(item['source_kind'],item['rule']['regex'],item['rule']['event_type'])
        if signature not in pool and len(pool)>=128:continue
        if signature in pool:
            pool[signature]['messages'].update(item['messages'])
        else:pool[signature]={**item,'messages':set(item['messages'])}


def matching(group,kind):
    pool=_active.get()
    if not pool:return None
    messages={row['message'] for row in group['lines']}
    if not messages:return None
    for item in pool.values():
        if item['source_kind']!=kind and messages<=item['messages']:
            key=group['group_id']+':shared_'+hashlib.sha256(item['rule']['regex'].encode()).hexdigest()[:12]
            return {**item,'rule':{**item['rule'],'id':key,'template':''}}
    return None
