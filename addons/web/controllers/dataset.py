# Part of Odoo. See LICENSE file for full copyright and licensing details.
import threading

from werkzeug.exceptions import NotFound

from odoo import http
from odoo.http import request
from odoo.service.model import call_kw

from .utils import clean_action, get_hub_info


class DataSet(http.Controller):

    def _call_kw_readonly(self, rule, args):
        params = request.get_json_data()['params']
        try:
            model_class = request.registry[params['model']]
        except KeyError as e:
            raise NotFound() from e
        method_name = params['method']
        for cls in model_class.__mro__:
            method = getattr(cls, method_name, None)
            if method is not None and hasattr(method, '_readonly'):
                return method._readonly
        return False

    @http.route(['/web/dataset/call_kw', '/web/dataset/call_kw/<path:path>'], type='jsonrpc', auth="user", replica=_call_kw_readonly)
    def call_kw(self, model, method, args, kwargs, path=None):
        if path != f'{model}.{method}':
            threading.current_thread().rpc_model_method = f'{model}.{method}'
        return call_kw(request.env[model], method, args, kwargs)

    @http.route(['/web/dataset/call_button', '/web/dataset/call_button/<path:path>'], type='jsonrpc', auth="user", replica=_call_kw_readonly)
    def call_button(self, model, method, args, kwargs, path=None):
        if path != f'{model}.{method}':
            threading.current_thread().rpc_model_method = f'{model}.{method}'
        action = call_kw(request.env[model], method, args, kwargs)
        if isinstance(action, dict) and action.get('type') != '':  # noqa: PLC1901
            res_ids = args[0] if args and isinstance(args[0], list) else []
            if len(res_ids) == 1:
                action_id = action.get('id') if isinstance(action.get('id'), int) else None
                hub = get_hub_info(request.env, res_ids[0], model, action_id=action_id, method=method)
                if hub:
                    action['hub'] = hub
                    action['display_name'] = hub['display_name']
            return clean_action(action, env=request.env)
        return False
