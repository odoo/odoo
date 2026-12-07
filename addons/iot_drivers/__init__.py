from functools import wraps
import requests

from . import connection_manager
from . import controllers
from . import event_manager
from . import exception_logger
from . import http
from . import interface
from . import main
from . import tools
from . import websocket_client
from . import iot_handlers


def set_default_options(func):
    @wraps(func)
    def wrapper(session, method, url, *args, headers=None, **kwargs):
        headers = headers or {}
        headers['User-Agent'] = 'OdooIoTBox/1.0'
        server_url = tools.helpers.get_odoo_server_url()
        db_name = tools.system.get_conf('db_name')
        if server_url and db_name and url.startswith(server_url) and '/web/login?db=' not in url:
            headers['X-Odoo-Database'] = db_name
        return func(session, method, url, *args, headers=headers, **kwargs)

    return wrapper


requests.Session.request = set_default_options(requests.Session.request)

main.manager.start()
