import base64
import json
import logging
import re
import requests
import time
import urllib.parse
import websocket

from http.cookiejar import DefaultCookiePolicy
from threading import Thread, local

from odoo.addons.iot_drivers.tools import communication, helpers, system
from odoo.addons.iot_drivers.tools.system import IOT_IDENTIFIER

_logger = logging.getLogger(__name__)
DOCUMENT_URL_FIELDS = {"document_url": "document", "receipt_url": "receipt"}
DOCUMENT_URL_RE = re.compile(r"/web/content/\d+\?access_token=[\w-]+")
websocket.enableTrace(_logger.isEnabledFor(logging.DEBUG), level=logging.getLevelName(_logger.getEffectiveLevel()))


class _ThreadSession(local):
    def __init__(self):
        self.session = requests.Session()
        self.session.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))


_thread_session = _ThreadSession()


@helpers.require_db
def send_to_controller(params, method="send_websocket", server_url=None):
    """Confirm the operation's completion by sending a response back to the Odoo server

    :param params: the parameters to send back to the server
    :param method: method to call on the IoT box controller
    :param server_url: URL of the Odoo server (provided by decorator).
    """
    request_path = f"{server_url}/iot/box/{method}"
    try:
        response = _thread_session.session.post(request_path, json={'params': params}, timeout=5)
        response.raise_for_status()
    except requests.exceptions.RequestException:
        _logger.exception('Could not reach database URL: %s', request_path)


def on_error(ws, error):
    _logger.error("websocket received an error: %s", error)


class WebsocketClient(Thread):
    channel = ""

    def on_open(self, ws):
        """When the client is set up, sends a message to subscribe"""
        ws.send(json.dumps({
            'event_name': 'subscribe',
            'data': {
                'channels': [self.channel] if self.channel else [],  # TODO: remove when v19 is deprecated
                'last': self.last_message_id,
                'check_outdated': False,
                'iot_token': helpers.get_token(),
                'mac_address': system.get_mac_address(),  # TODO: remove when v18 is deprecated
                'identifier': IOT_IDENTIFIER,  # TODO: remove when v19 is deprecated
            }
        }))

    def on_message(self, ws, messages):
        """Synchronously handle messages received by the websocket."""
        for message in json.loads(messages):
            self.last_message_id = message["id"]
            payload = message['message']['payload']
            message_type = message['message']['type']

            if payload.get('iot_identifier') != IOT_IDENTIFIER:
                continue

            url_field = next((field for field in DOCUMENT_URL_FIELDS if field in payload), None)
            if url_field:
                try:
                    payload[DOCUMENT_URL_FIELDS[url_field]] = self._fetch_document(
                        payload.pop(url_field),
                    )
                except (requests.exceptions.RequestException, ValueError):
                    _logger.exception(
                        'Could not fetch the IoT document for device %s (operation %s)',
                        payload.get('device_identifier'),
                        payload.get('session_id'),
                    )
                    send_to_controller(
                        {
                            'session_id': payload.get('session_id', '0'),
                            'iot_box_identifier': IOT_IDENTIFIER,
                            'device_identifier': payload.get('device_identifier', IOT_IDENTIFIER),
                            'status': 'error',
                            'message': 'ERROR_FETCH_PAYLOAD',
                        }
                    )
                    continue

            result = communication.handle_message(message_type, 'ws', **payload)
            if result:
                send_to_controller(result)

    def _fetch_document(self, url):
        """Fetch a large document that the server sent as a URL, in base64."""
        # Any user can send this URL: keep the request on the paired database.
        if not DOCUMENT_URL_RE.fullmatch(url):
            msg = f"Invalid document URL: {url}"
            raise ValueError(msg)
        response = requests.get(
            f'{self.server_url}{url}',
            timeout=10,
            allow_redirects=False,
        )
        if response.status_code != 200:
            msg = f"Unexpected status: {response.status_code}"
            raise requests.exceptions.HTTPError(msg, response=response)
        return base64.b64encode(response.content).decode()

    def on_close(self, ws, close_status_code, close_msg):
        _logger.warning("websocket closed with status code %s (%s)", close_status_code, close_msg)

    def __init__(self, channel: str, server_url: str):
        """This class will not be instantiated if no db is connected.

        :param channel: WebSocket channel provided by db, used for retro compatibility (optional).
        :param server_url: URL of the Odoo server.
        """
        self.channel = channel
        self.server_url = server_url
        url_parsed = urllib.parse.urlsplit(server_url)
        scheme = url_parsed.scheme.replace("http", "ws", 1)
        self.websocket_url = urllib.parse.urlunsplit((scheme, url_parsed.netloc, 'websocket', '', ''))
        self.db_name = system.get_conf('db_name') or ''
        self.session_id = ''
        self.last_message_id = 0
        super().__init__(daemon=True, name="WebsocketClient")

    def run(self):
        try:
            session_response = requests.get(
                self.server_url + "/web/login?db=" + self.db_name,
                allow_redirects=False,
                timeout=10,
            )
            if session_id := session_response.cookies.get("session_id"):
                self.session_id = session_id
            else:
                _logger.error("Failed to get session ID, status %s", session_response.status_code)
        except requests.RequestException:
            _logger.exception("Failed to get session ID")

        self.ws = websocket.WebSocketApp(self.websocket_url,
            header={"User-Agent": "OdooIoTBox/1.0", "Cookie": f"session_id={self.session_id}"},
            on_open=self.on_open, on_message=self.on_message,
            on_error=on_error, on_close=self.on_close)

        # The IoT synchronised servers can stop in 2 ways that we need to handle:
        #  A. Gracefully:
        #   In this case a disconnection signal is sent to the IoT-box
        #   The websocket is properly closed, but it needs to be established a new connection when
        #   the server will be back.
        #
        # B. Forced/killed:
        #   In this case there is no disconnection signal received
        #
        #   This will also happen with the graceful quit as `reconnect` will trigger if the server
        #   is offline while attempting the new connection
        while True:
            try:
                run_res = self.ws.run_forever(reconnect=10)
                _logger.debug("websocket run_forever return with %s", run_res)
            except Exception:
                _logger.exception("An unexpected exception happened when running the websocket")
            _logger.debug('websocket will try to restart in 10 seconds')
            time.sleep(10)
