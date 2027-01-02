import hmac
import json
import os
import logging
from pathlib import Path

from psycopg2.errors import DeadlockDetected, SerializationFailure
from odoo import http
from odoo.exceptions import AccessError, ValidationError
from odoo.http import request
from odoo.addons.portauth_odoo.portauth_chain.supplier_receiver import Receiver
from odoo.addons.portauth_odoo.portauth_chain.header import decode_chain
from ..supplier_repository import OdooStore

_logger = logging.getLogger(__name__)

ADMIN_ROUTES = ['/admin/seed', '/admin/payment', '/admin/snapshot', '/admin/evidence']


def reply(status, value):
    return request.make_json_response(value, status=status, headers={'Cache-Control': 'no-store'})


def body(limit=131072):
    size = request.httprequest.content_length
    if not size or size > limit or request.httprequest.headers.get('Transfer-Encoding'):
        raise ValueError('Invalid request length')
    value = json.loads(request.httprequest.get_data(cache=True))
    if not isinstance(value, dict):
        raise ValueError('Expected an object')
    return value


class SupplierController(http.Controller):
    @http.route('/health', type='http', auth='none', methods=['GET'], csrf=False, save_session=False)
    def health(self):
        return reply(200, {'status': 'ok', 'extensionVersion': 'odoo-19-1',
                           'capabilities': ['supplier_receiver', 'native_evidence', 'state_snapshot', 'isolated_seed', 'odoo_supplier']})

    @http.route(ADMIN_ROUTES, type='http', auth='public', methods=['POST'], csrf=False, save_session=False)
    def admin(self):
        expected = os.environ.get('PORTAUTH_COMPANY_ADMIN_KEY', '')
        if not expected or not hmac.compare_digest(request.httprequest.headers.get('Authorization', ''), 'Bearer ' + expected):
            return reply(401, {'error': 'unauthorized'})
        try:
            data = body()
            # Administrator-only setup/read boundary. No route can confirm an
            # order or create a remittance; those require the portable chain.
            model = request.env['portauth.supplier.scenario'].sudo()
            with request.env.cr.savepoint():
                if request.httprequest.path == '/admin/seed':
                    return reply(201, model._seed(data))
                scenario = model.search([('namespace', '=', data.get('namespace'))], limit=1)
                if not scenario:
                    raise ValidationError('Unknown namespace')
                if request.httprequest.path == '/admin/payment':
                    return reply(200, scenario._record_payment(data))
                if set(data) != {'namespace'}:
                    raise ValidationError('Invalid query')
                if request.httprequest.path == '/admin/snapshot':
                    return reply(200, scenario._snapshot())
                return reply(200, scenario._export())
        except (ValueError, TypeError, KeyError, AccessError, ValidationError):
            return reply(400, {'error': 'invalid_request'})
        except (DeadlockDetected, SerializationFailure):
            raise  # Let Odoo retry the original request and idempotency key.
        except Exception:
            _logger.exception('Supplier administrative operation failed')
            return reply(503, {'error': 'administrative_operation_failed'})

    @http.route(['/order/check', '/order/accept', '/remittance'], type='http', auth='public', methods=['POST'], csrf=False, save_session=False)
    def business(self):
        try:
            data = body(16384)
            encoded = request.httprequest.headers.get('X-PortAuth-Chain', '')
            if len(encoded) > 32768:
                raise ValueError('Oversized chain')
            chain = decode_chain(encoded)
            key = request.httprequest.headers.get('Idempotency-Key', '')
            root_file = Path(os.environ.get('PORTAUTH_ROOT_JWKS_FILE', '/srv/jwks/buyer_issuer.json'))
            root_kid = json.loads(root_file.read_text())['keys'][0]['kid']
            env = request.env['portauth.supplier.scenario'].sudo().env
            receiver = Receiver(None, engine_url=os.environ.get('PORTAUTH_ENGINE_URL', 'http://portauth-engine:3200'),
                                root_kid=root_kid, store_factory=lambda _path, capability: OdooStore(env, capability))
            status, value = receiver.handle(request.httprequest.path, data, chain, key)
            return reply(status, value)
        except (ValueError, TypeError, KeyError):
            return reply(403, {'status': 'DENY', 'constraint': 'invalid_request', 'outcome': 'denied'})
        except (DeadlockDetected, SerializationFailure):
            raise  # Let Odoo retry the original request and idempotency key.
        except Exception:
            _logger.exception('Supplier protected operation failed')
            return reply(503, {'status': 'ERROR', 'constraint': 'receiver_unavailable', 'outcome': 'not_committed'})
