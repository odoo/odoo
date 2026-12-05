"""Server-only authorization scope; RPC context dictionaries cannot supply it."""
from contextlib import contextmanager
from contextvars import ContextVar
from odoo.exceptions import AccessError

_scope = ContextVar('portauth_supplier_authorized_mutation', default=None)


@contextmanager
def internal_scope(action, scenario_id):
    token = _scope.set((action, scenario_id))
    try:
        yield
    finally:
        _scope.reset(token)


def require_scope(scenario_ids, actions=('seed', 'accept', 'remit')):
    active = _scope.get()
    if not active or active[0] not in actions or set(scenario_ids) != {active[1]}:
        raise AccessError('Brenner business writes require a verified receiver action.')
