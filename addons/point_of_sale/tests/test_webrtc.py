# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json

try:
    import websocket
except ImportError:
    websocket = None

from odoo.http.session import session_store
from odoo.tests import tagged
from odoo.tests.common import HOST, JsonRpcException, new_test_user
from odoo.tools import mute_logger

from odoo.addons.bus.tests.common import BusCase, BusResult, WebsocketCase
from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon


@tagged('post_install', '-at_install')
class TestWebrtcRoutes(TestPointOfSaleHttpCommon, BusCase):
    """ The server relays the WebRTC signaling messages, and the messages between devices that WebRTC
    didn't reach, on the bus channel of the config (of its access token for the customer displays). """

    ROUTES = ('signal', 'relay', 'terminal_signal', 'terminal_relay')
    # Terminal of the customer displays
    IDENTIFIER = 'terminal1'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.main_pos_config._ensure_access_token()
        cls.sdp = {'type': 'offer', 'sdp': 'v=0'}
        cls.answer_sdp = {'type': 'answer', 'sdp': 'v=0'}
        cls.candidate = {
            'candidate': 'candidate:1 1 udp 2122260223 192.168.1.10 50000 typ host',
            'sdpMid': '0',
            'sdpMLineIndex': 0,
            'usernameFragment': 'ufrag',
        }

    def signal(self, message, config=None):
        config = config or self.main_pos_config
        return self.make_jsonrpc_request('/pos/webrtc/config/signal', {
            'config_id': config.id,
            'message': message,
        })

    def relay(self, sender, message, exclude=(), config=None):
        config = config or self.main_pos_config
        return self.make_jsonrpc_request('/pos/webrtc/config/relay', {
            'config_id': config.id,
            'sender': sender,
            'message': message,
            'exclude': exclude,
        })

    def expected_signal(self, message, config=None):
        config = config or self.main_pos_config
        return BusResult((config, "webrtc"), f"WEBRTC_CONFIG_SIGNAL-{config.id}", message)

    def expected_relay(self, sender, message, exclude=(), config=None):
        config = config or self.main_pos_config
        payload = {'sender': sender, 'message': message, 'exclude': list(exclude)}
        return BusResult((config, "webrtc"), f"WEBRTC_CONFIG_RELAY-{config.id}", payload)

    def terminal_signal(self, message, config=None):
        config = config or self.main_pos_config
        return self.make_jsonrpc_request('/pos/webrtc/customer_display_terminal/signal', {
            'config_id': config.id,
            'identifier': self.IDENTIFIER,
            'message': message,
        })

    def terminal_relay(self, sender, message, config=None):
        config = config or self.main_pos_config
        return self.make_jsonrpc_request('/pos/webrtc/customer_display_terminal/relay', {
            'config_id': config.id,
            'identifier': self.IDENTIFIER,
            'sender': sender,
            'message': message,
            'exclude': [],
        })

    def display_signal(self, message, identifier=None, access_token=None):
        config = self.main_pos_config
        return self.make_jsonrpc_request('/pos/webrtc/customer_display/signal', {
            'config_id': config.id,
            'identifier': identifier or self.IDENTIFIER,
            'access_token': access_token or config.access_token,
            'message': message,
        })

    def expected_customer_display(self, kind, payload, identifier=None, config=None):
        """ The notification of a customer display message, `kind` being 'SIGNAL' or 'RELAY'. """
        config = config or self.main_pos_config
        token = config.access_token
        type_ = f"{token}-WEBRTC_CUSTOMER_DISPLAY_{kind}-{identifier or self.IDENTIFIER}"
        return BusResult(token, type_, payload)

    def send(self, route, sender, config=None):
        """ Sends a valid message from `sender` through `route` (one of `ROUTES`). """
        announce = {'type': 'announce', 'from': sender}
        if route == 'signal':
            return self.signal(announce, config)
        if route == 'relay':
            return self.relay(sender, {'type': 'foo'}, config=config)
        if route == 'terminal_signal':
            return self.terminal_signal(announce, config)
        return self.terminal_relay(sender, {'type': 'foo'}, config)

    def expected(self, route, sender, config=None):
        """ The notification of the message of `send`. """
        announce = {'type': 'announce', 'from': sender}
        if route == 'signal':
            return self.expected_signal(announce, config)
        if route == 'relay':
            return self.expected_relay(sender, {'type': 'foo'}, config=config)
        if route == 'terminal_signal':
            return self.expected_customer_display('SIGNAL', {**announce, 'role': 'terminal'}, config=config)
        payload = {'sender': sender, 'message': {'type': 'foo'}, 'exclude': []}
        return self.expected_customer_display('RELAY', payload, config=config)

    def device_id(self, name, session=None):
        """ The id of a device `name` running in `session` (default: the current one). """
        session = session or self.session
        return f"{name}.{self.env['pos.config']._get_webrtc_session_tag(session.sid)}"

    def assertRefused(self, exception_name, send, *args, **kwargs):
        """ Calling `send` raises `exception_name` and nothing is sent on the bus. """
        with self.assertBus([]), self.assertRaises(JsonRpcException) as error:
            send(*args, **kwargs)
        self.assertEqual(error.exception.args[0], exception_name)

    def test_signal_valid_messages(self):
        """ The valid signaling messages of each type are relayed as is. """
        self.authenticate('pos_user', 'pos_user')
        # Two devices in the same browser (e.g. two tabs) share their session.
        a, b = self.device_id('a'), self.device_id('b')
        messages = [
            {'type': 'announce', 'from': a},
            {'type': 'announce', 'from': b, 'to': a},
            {'type': 'offer', 'from': a, 'to': b, 'attempt': 1, 'sdp': self.sdp},
            {'type': 'answer', 'from': b, 'to': a, 'attempt': 1, 'sdp': self.answer_sdp},
            # ICE restart
            {'type': 'offer', 'from': a, 'to': b, 'attempt': 2, 'sdp': self.sdp, 'restart': True},
            {'type': 'answer', 'from': b, 'to': a, 'attempt': 2, 'sdp': self.answer_sdp},
            {'type': 'candidates', 'from': a, 'to': b, 'attempt': 1, 'candidates': [self.candidate]},
            # The browsers may leave the media id, its index or the ICE username unset.
            {'type': 'candidates', 'from': b, 'to': a, 'attempt': 1, 'candidates': [
                {**self.candidate, 'sdpMid': None, 'usernameFragment': None},
                {**self.candidate, 'sdpMLineIndex': None},
            ]},
        ]
        for index, message in enumerate(messages):
            with self.subTest(index=index, type=message['type'], to=message.get('to')):
                with self.assertBus([self.expected_signal(message)]):
                    self.signal(message)

    @mute_logger('odoo.http')
    def test_signal_invalid_messages(self):
        """ A signaling message that doesn't follow the protocol exactly raises and isn't sent. """
        self.authenticate('pos_user', 'pos_user')

        def offer(**values):
            return {'type': 'offer', 'from': 'a', 'to': 'b', 'attempt': 1, 'sdp': self.sdp, **values}

        def answer(**values):
            return {'type': 'answer', 'from': 'b', 'to': 'a', 'attempt': 1, 'sdp': self.answer_sdp, **values}

        def candidates(*candidates, **values):
            return {'type': 'candidates', 'from': 'a', 'to': 'b', 'attempt': 1, 'candidates': list(candidates), **values}

        def candidate(**values):
            return candidates({**self.candidate, **values})

        def without(message, key):
            return {k: v for k, v in message.items() if k != key}

        invalid_messages = {
            'not a dict': 'announce',
            'unknown type': {'type': 'bye', 'from': 'a'},
            'no type': {'from': 'a'},
            'no from': {'type': 'announce'},
            'from not a string': {'type': 'announce', 'from': 42},
            'to not a string': {'type': 'announce', 'from': 'a', 'to': 42},
            # Only an announce can be sent to every device.
            'offer without to': without(offer(), 'to'),
            'answer without to': without(answer(), 'to'),
            # Ids.
            'empty from': {'type': 'announce', 'from': ''},
            'empty to': {'type': 'announce', 'from': 'a', 'to': ''},
            'sent to itself': {'type': 'announce', 'from': 'a', 'to': 'a'},
            # Attempt number.
            'offer without attempt': without(offer(), 'attempt'),
            'answer without attempt': without(answer(), 'attempt'),
            'attempt not an integer': offer(attempt='1'),
            'attempt a boolean': offer(attempt=True),
            'attempt a float': offer(attempt=1.0),
            'attempt zero': offer(attempt=0),
            'attempt negative': answer(attempt=-1),
            'announce with attempt': {'type': 'announce', 'from': 'a', 'attempt': 1},
            # Session description.
            'offer without sdp': without(offer(), 'sdp'),
            'answer without sdp': without(answer(), 'sdp'),
            'announce with sdp': {'type': 'announce', 'from': 'a', 'sdp': self.sdp},
            'sdp not a dict': offer(sdp='v=0'),
            'sdp null': offer(sdp=None),
            'sdp without sdp': offer(sdp={'type': 'offer'}),
            'sdp without type': offer(sdp={'sdp': 'v=0'}),
            'sdp text not a string': offer(sdp={'type': 'offer', 'sdp': 42}),
            'sdp with another key': offer(sdp={**self.sdp, 'extra': 'x'}),
            'offer with an answer sdp': offer(sdp=self.answer_sdp),
            'answer with an offer sdp': answer(sdp=self.sdp),
            # Candidates.
            'candidates without to': without(candidate(), 'to'),
            'candidates without attempt': without(candidate(), 'attempt'),
            'candidates with attempt zero': candidate(attempt=0),
            'candidates without candidates': without(candidate(), 'candidates'),
            'candidates not a list': candidates(candidates=self.candidate),
            'no candidates': candidates(),
            'candidate not a dict': candidates('candidate:1 1 udp 1 192.168.1.10 50000 typ host'),
            'candidate without candidate': candidates(without(self.candidate, 'candidate')),
            'candidate without sdpMid': candidates(without(self.candidate, 'sdpMid')),
            'candidate with another key': candidate(port=50000),
            'candidate empty': candidate(candidate=''),
            'candidate not a string': candidate(candidate=42),
            'sdpMid not a string': candidate(sdpMid=0),
            'sdpMLineIndex negative': candidate(sdpMLineIndex=-1),
            'sdpMLineIndex a string': candidate(sdpMLineIndex='0'),
            'sdpMLineIndex a boolean': candidate(sdpMLineIndex=False),
            'usernameFragment not a string': candidate(usernameFragment=42),
            'one invalid candidate among valid ones': candidates(self.candidate, {**self.candidate, 'candidate': ''}),
            'candidates with sdp': candidate(sdp=self.sdp),
            'offer with candidates': offer(candidates=[self.candidate]),
            # ICE restart: only an offer can be one, and only with `true`.
            'restart false': offer(restart=False),
            'restart null': offer(restart=None),
            'restart an integer': offer(restart=1),
            'restart a string': offer(restart='true'),
            'answer with restart': answer(restart=True),
            'candidates with restart': candidate(restart=True),
            'announce with restart': {'type': 'announce', 'from': 'a', 'restart': True},
            # Unknown keys.
            'announce with an unknown key': {'type': 'announce', 'from': 'a', 'group': 'x'},
            'offer with an unknown key': offer(uid=2),
        }
        for case, message in invalid_messages.items():
            with self.subTest(case=case):
                self.assertRefused('odoo.exceptions.ValidationError', self.signal, message)

    @mute_logger('odoo.http')
    def test_signal_limits(self):
        """ A signaling message of up to 64 KB and 20 candidates is relayed, a bigger one raises. """
        self.authenticate('pos_user', 'pos_user')
        a = self.device_id('a')

        def offer(size):
            """ An offer of `size` bytes once serialized (a real one is a few KB). """
            message = {'type': 'offer', 'from': a, 'to': 'b', 'attempt': 1, 'sdp': {'type': 'offer', 'sdp': ''}}
            message['sdp']['sdp'] = 'v' * (size - len(json.dumps(message).encode()))
            return message

        def candidates(count, candidate=None):
            candidate = candidate or self.candidate
            return {'type': 'candidates', 'from': a, 'to': 'b', 'attempt': 1, 'candidates': [candidate] * count}

        for message in (offer(64 * 1024), candidates(20)):
            with self.assertBus([self.expected_signal(message)]):
                self.signal(message)

        too_big = {
            'offer over 64 KB': offer(64 * 1024 + 1),
            'more than 20 candidates': candidates(21),
            # The candidates count too: 20 big ones are too much.
            'candidates over 64 KB': candidates(20, {**self.candidate, 'candidate': 'c' * 4_000}),
        }
        for case, message in too_big.items():
            with self.subTest(case=case):
                self.assertRefused('odoo.exceptions.ValidationError', self.signal, message)

    def test_relay_valid_messages(self):
        """ A valid message is relayed as is, with the devices to exclude. """
        self.authenticate('pos_user', 'pos_user')
        a = self.device_id('a')
        cases = {
            'to every device': ({'type': 'snooze', 'orderId': 1}, []),
            'except the devices reached over WebRTC': ({'type': 'snooze', 'orderId': 1}, ['b.x', 'c.y']),
            'any type, any content': ({'type': 'foo', 'nested': {'list': [1, None, 'x']}}, []),
        }
        for case, (message, exclude) in cases.items():
            with self.subTest(case=case):
                with self.assertBus([self.expected_relay(a, message, exclude)]):
                    self.relay(a, message, exclude)

    @mute_logger('odoo.http')
    def test_relay_invalid_messages(self):
        """ An invalid relay raises and nothing is sent on the bus. """
        self.authenticate('pos_user', 'pos_user')
        a = self.device_id('a')
        message = {'type': 'foo'}
        cases = {
            # Sender.
            'sender not a string': (42, message, []),
            'sender empty': ('', message, []),
            'sender null': (None, message, []),
            # Message.
            'message not a dict': (a, 'foo', []),
            'message a list': (a, ['foo'], []),
            'message null': (a, None, []),
            'no type': (a, {'orderId': 1}, []),
            'type empty': (a, {'type': ''}, []),
            'type not a string': (a, {'type': 42}, []),
            'type null': (a, {'type': None}, []),
            # Devices to exclude.
            'exclude not a list': (a, message, 'b.x'),
            'exclude a dict': (a, message, {'b.x': True}),
            'exclude null': (a, message, None),
            'excluded id not a string': (a, message, [1]),
            'excluded id null': (a, message, ['b.x', None]),
            'excluded id empty': (a, message, ['b.x', '']),
        }
        for case, (sender, message, exclude) in cases.items():
            with self.subTest(case=case):
                self.assertRefused('odoo.exceptions.ValidationError', self.relay, sender, message, exclude)

    @mute_logger('odoo.http')
    def test_relay_limits(self):
        """ A message of up to 1 MB, 100 devices to exclude and ids of up to 64 characters are relayed, more raises. """
        # The size limit only covers the message.
        self.authenticate('pos_user', 'pos_user')
        tag_length = len(self.device_id(''))
        sender = self.device_id('a' * (64 - tag_length))
        long_sender = self.device_id('a' * (65 - tag_length))
        self.assertEqual(len(sender), 64)
        exclude = ['b' * 64] + [f'device{index}.x' for index in range(99)]

        def message(size):
            """ A message of `size` bytes once serialized. """
            message = {'type': 'foo', 'data': ''}
            message['data'] = 'x' * (size - len(json.dumps(message).encode()))
            return message

        with self.assertBus([self.expected_relay(sender, message(1024 * 1024), exclude)]):
            self.relay(sender, message(1024 * 1024), exclude)

        too_big = {
            'message over 1 MB': (sender, message(1024 * 1024 + 1), []),
            'more than 100 excluded devices': (sender, {'type': 'foo'}, [*exclude, 'device100.x']),
            'sender over 64 characters': (long_sender, {'type': 'foo'}, []),
            'excluded id over 64 characters': (sender, {'type': 'foo'}, ['b' * 65]),
        }
        for case, args in too_big.items():
            with self.subTest(case=case):
                self.assertRefused('odoo.exceptions.ValidationError', self.relay, *args)

    @mute_logger('odoo.http')
    def test_reject_forged_sender(self):
        """ A device can only send messages from an id of its own session. """
        self.authenticate('pos_user', 'pos_user')
        victim = self.device_id('victim')
        cases = {
            # Seen on the channel of the config, used from another session.
            'id of another user': ('pos_admin', lambda: victim),
            'id of another session of the same user': ('pos_user', lambda: victim),
            'id without session tag': ('pos_user', lambda: 'victim'),
            'own tag not at the end': ('pos_user', lambda: f"{self.device_id('x')}.victim"),
        }
        for route in self.ROUTES:
            for case, (login, sender) in cases.items():
                with self.subTest(route=route, case=case):
                    self.authenticate(login, login)
                    self.assertRefused('odoo.exceptions.AccessError', self.send, route, sender())

    def test_sender_id_survives_session_rotation(self):
        """ A device keeps its id and can still send messages after a session rotation. """
        session = self.authenticate('pos_user', 'pos_user')
        a = self.device_id('a')
        old_sid = session.sid
        # What the server does to a session older than SESSION_ROTATION_INTERVAL.
        session_store().rotate(session, self.env, soft=True)
        self.opener.cookies.set('session_id', session.sid, domain=HOST)
        self.assertNotEqual(session.sid, old_sid)
        for route in self.ROUTES:
            with self.subTest(route=route), self.assertBus([self.expected(route, a)]):
                self.send(route, a)

    @mute_logger('odoo.http')
    def test_access_rights(self):
        """ Only users who can read the config can send messages on its channel. """
        new_test_user(self.env, login='no_pos_user', password='no_pos_user', groups='base.group_user')
        for route in self.ROUTES:
            with self.subTest(route=route):
                self.authenticate('no_pos_user', 'no_pos_user')
                self.assertRefused('odoo.exceptions.AccessError', self.send, route, self.device_id('a'))
                self.authenticate(None, None)
                self.assertRefused('odoo.http.session.SessionExpiredException', self.send, route, 'a')

    def test_config_isolation(self):
        """ A message is only sent on the channel of its config. """
        other_config = self.env['pos.config'].create({'name': 'Other shop'})
        other_config._ensure_access_token()
        self.authenticate('pos_user', 'pos_user')
        a = self.device_id('a')
        for route in self.ROUTES:
            for config in (self.main_pos_config, other_config):
                with self.subTest(route=route, config=config.name):
                    with self.assertBus([self.expected(route, a, config)]):
                        self.send(route, a, config)

    @mute_logger('odoo.http')
    def test_customer_display_signal_roles(self):
        """ A customer display signals with the access token to the terminal it names, marked as a customer display. """
        self.authenticate(None, None)
        announce = {'type': 'announce', 'from': 'display'}
        for identifier in (self.IDENTIFIER, 'terminal2'):
            with self.subTest(identifier=identifier):
                expected = {**announce, 'role': 'customer_display'}
                with self.assertBus([self.expected_customer_display('SIGNAL', expected, identifier)]):
                    self.display_signal(announce, identifier)

        refused = {
            'wrong access token': ('werkzeug.exceptions.Unauthorized', announce, 'wrong'),
            # Only the server sets the role.
            'role in the message': ('odoo.exceptions.ValidationError', {**announce, 'role': 'terminal'}, None),
        }
        for case, (exception_name, message, access_token) in refused.items():
            with self.subTest(case=case):
                self.assertRefused(exception_name, self.display_signal, message, access_token=access_token)


@tagged('post_install', '-at_install')
class TestWebrtcChannel(TestPointOfSaleHttpCommon, WebsocketCase):
    """ Only the users of the config receive its signaling messages (network addresses). """

    def connect(self, login, channels):
        """ Open a websocket as `login` (None: public user) and subscribe it to `channels`. """
        # Else `authenticate` deletes the previous websocket's session, closing it.
        self.session = None
        if login:
            session = self.authenticate(login, login)
            ws = self.websocket_connect(cookie=f"session_id={session.sid}")
        else:
            ws = self.websocket_connect()
        # The env of the test runs as a user who can't read the bus.
        self.subscribe(ws, channels, self.env['bus.bus'].sudo()._bus_last_id())
        return ws

    def received_signals(self, ws, timeout):
        """ The WebRTC signaling messages received by `ws` until nothing comes for `timeout` seconds. """
        ws.settimeout(timeout)
        signals = []
        try:
            while True:
                data = ws.recv()
                # Anything but a text frame: the server closed the websocket.
                self.assertTrue(data, "The websocket was closed by the server")
                for notification in json.loads(data):
                    if 'WEBRTC_CONFIG_SIGNAL' in notification['message']['type']:
                        signals.append(notification['message'])
                if signals:
                    return signals
        except websocket.WebSocketTimeoutException:
            return signals

    def test_only_users_of_the_config_receive_the_signals(self):
        """ Only a user who can read the config receives its signals, whatever the others ask for. """
        config = self.main_pos_config
        config._ensure_access_token()
        other_config = self.env['pos.config'].create({'name': 'Other shop'})
        private_channel = f"pos.config_webrtc_{config.id}"
        missing_id = self.env['pos.config'].sudo().search([], order='id desc', limit=1).id + 1
        new_test_user(self.env, login='no_pos_user', password='no_pos_user', groups='base.group_user')
        # The channel of a deleted config is ignored, the other channels still work.
        device = self.connect('pos_user', [f"pos.config_webrtc_{missing_id}", private_channel])
        # The customer display and the self order subscribe to the access token.
        customer_display = self.connect(None, [config.access_token])
        public_asking = self.connect(None, [config.access_token, private_channel])
        no_access = self.connect('no_pos_user', [config.access_token, private_channel])
        malformed = self.connect('pos_user', [f"pos.config_webrtc_{config.id}x", "pos.config_webrtc_"])
        other_config_device = self.connect('pos_user', [f"pos.config_webrtc_{other_config.id}"])

        message = {'type': 'announce', 'from': 'a.tag'}
        config._webrtc_config_signal(message, sender_tag='tag')
        self.trigger_notification_dispatching()

        self.assertEqual(
            self.received_signals(device, timeout=5),
            [{'type': f"WEBRTC_CONFIG_SIGNAL-{config.id}", 'payload': message}],
        )
        # The notification was dispatched to every websocket at once.
        for name, ws in [
            ('customer display', customer_display),
            ('public client asking for the channel', public_asking),
            ('user without access', no_access),
            ('malformed channel names', malformed),
            ('device of another config', other_config_device),
        ]:
            with self.subTest(client=name):
                self.assertEqual(self.received_signals(ws, timeout=0.5), [])


@tagged('post_install', '-at_install', 'is_tour')
class TestWebrtcUi(TestPointOfSaleHttpCommon):
    """ Devices of the same PoS, each one in its own browser, connect and say "Hi".
    Their ids are fixed by `patchWebrtcForTests`, so that the tours know which one offers. """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # A third cashier, for the tests with three devices.
        cls.pos_user_2 = cls.env['res.users'].create({
            'name': 'Another PoS man',
            'login': 'pos_user_2',
            'password': 'pos_user_2',
            'group_ids': [
                (4, cls.env.ref('base.group_user').id),
                (4, cls.env.ref('point_of_sale.group_pos_user').id),
            ],
        })

    def _browser_open(self, browsers, *args, **kwargs):
        # Without a capture permission, Chrome hides the network interfaces from WebRTC: without
        # a route to the internet (e.g. on runbot), the devices would have no address to connect.
        browsers[0]._websocket_request('Browser.grantPermissions', params={
            'permissions': ['audioCapture'],
            'origin': self.base_url(),
        })
        return super()._browser_open(browsers, *args, **kwargs)

    def start_devices(self, *devices, without_webrtc=()):
        """ Open the `(tour_name, device_id, login)` devices in order and run their tours at the same time.
        The devices in `without_webrtc` get a browser without WebRTC. """
        # Open the session beforehand, so that the devices don't try to open it.
        self.main_pos_config.with_user(self.pos_user).open_ui()
        self.main_pos_config.current_session_id.set_opening_control(0, "")
        url = f"{self._get_url()}?debug_webrtc=1"
        # A longer timeout than the default: some devices wait for another one to reload or reconnect.
        self.start_tours(*(
            {
                'url_path': url,
                'tour_name': tour_name,
                'login': login,
                'cookies': {
                    'webrtc_test_id': device_id,
                    **({'webrtc_test_no_rtc': '1'} if device_id in without_webrtc else {}),
                },
                # Open the next device once this one announced (or found no WebRTC), to keep the
                # announces in order.
                'ready': f"""odoo.isTourReady({tour_name!r}) && window.posmodel?.configNetwork.logger.logs().some(
                    (log) => log.type === "signal" && log.text === "sent announce to all"
                        || log.type === "lifecycle" && log.text === "WebRTC not supported"
                )""",
            }
            for tour_name, device_id, login in devices
        ), timeout=120)

    def test_webrtc_devices(self):
        """ Each pair of devices connects once, and a leaving device is dropped without retrying. """
        # Three devices: each pair connects once, whichever is open first, and each device gets two
        # "Hi". A leaving device says bye: the others drop it without retrying and keep talking.
        self.start_devices(
            ('test_webrtc_devices_t2', 'device2', 'pos_admin'),
            ('test_webrtc_devices_t1', 'device1', 'pos_user'),
            ('test_webrtc_devices_t3', 'device3', 'pos_user_2'),
        )

    def test_webrtc_server_cut_ice_restart(self):
        """ Devices cut from the server keep their connection, also across ICE restarts. """
        # Devices cut from the server keep talking, and keep their connection once back. Two ICE
        # restarts then keep the same connection and data channel.
        self.start_devices(
            ('test_webrtc_server_cut_ice_restart_t1', 'device1', 'pos_user'),
            ('test_webrtc_server_cut_ice_restart_t2', 'device2', 'pos_admin'),
        )

    def test_webrtc_snooze(self):
        """ An order notification closed on a device closes once on the others. """
        # Three devices, the third without WebRTC: the notification closes over WebRTC on the
        # second, and through the server on the third.
        self.start_devices(
            ('test_webrtc_snooze_t1', 'device1', 'pos_user'),
            ('test_webrtc_snooze_t2', 'device2', 'pos_admin'),
            ('test_webrtc_snooze_t3', 'device3', 'pos_user_2'),
            without_webrtc=('device3',),
        )
