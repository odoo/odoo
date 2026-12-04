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
class TestWebrtcSignal(TestPointOfSaleHttpCommon, BusCase):
    """ The server relays the WebRTC signaling messages on the bus channel of the config. """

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
        return self.make_jsonrpc_request('/pos/webrtc/signal', {
            'config_id': config.id,
            'message': message,
        })

    def expected(self, message, config=None):
        config = config or self.main_pos_config
        return BusResult((config, "webrtc"), f"WEBRTC_SIGNAL-{config.id}", message)

    def device_id(self, name, session=None):
        """ The id of a device `name` running in `session` (default: the current one). """
        session = session or self.session
        return f"{name}.{self.env['pos.config']._get_webrtc_session_tag(session.sid)}"

    def test_relay_valid_messages(self):
        """ The valid messages of each type are relayed as is. """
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
            {'type': 'candidate', 'from': a, 'to': b, 'attempt': 1, 'candidates': [self.candidate]},
            # The browsers may leave the media id, its index or the ICE username unset.
            {'type': 'candidate', 'from': b, 'to': a, 'attempt': 1, 'candidates': [
                {**self.candidate, 'sdpMid': None, 'usernameFragment': None},
                {**self.candidate, 'sdpMLineIndex': None},
            ]},
        ]
        for index, message in enumerate(messages):
            with self.subTest(index=index, type=message['type'], to=message.get('to')):
                with self.assertBus([self.expected(message)]):
                    self.signal(message)

    @mute_logger('odoo.http')
    def test_reject_invalid_messages(self):
        """ An invalid message raises and nothing is sent on the bus. """
        self.authenticate('pos_user', 'pos_user')
        invalid_messages = {
            'not a dict': 'announce',
            'unknown type': {'type': 'bye', 'from': 'a'},
            'no type': {'from': 'a'},
            'no from': {'type': 'announce'},
            'from not a string': {'type': 'announce', 'from': 42},
            'to not a string': {'type': 'announce', 'from': 'a', 'to': 42},
            'offer without sdp': {'type': 'offer', 'from': 'a', 'to': 'b'},
            'answer without sdp': {'type': 'answer', 'from': 'b', 'to': 'a'},
            'sdp not a dict': {'type': 'offer', 'from': 'a', 'to': 'b', 'sdp': 'v=0'},
        }
        for case, message in invalid_messages.items():
            with self.subTest(case=case):
                with self.assertBus([]), self.assertRaises(JsonRpcException) as error:
                    self.signal(message)
                self.assertEqual(error.exception.args[0], 'odoo.exceptions.ValidationError')

    @mute_logger('odoo.http')
    def test_reject_malformed_messages(self):
        """ A message that doesn't follow the protocol exactly raises and nothing is sent on the bus. """
        self.authenticate('pos_user', 'pos_user')

        def offer(**values):
            return {'type': 'offer', 'from': 'a', 'to': 'b', 'attempt': 1, 'sdp': self.sdp, **values}

        def answer(**values):
            return {'type': 'answer', 'from': 'b', 'to': 'a', 'attempt': 1, 'sdp': self.answer_sdp, **values}

        def candidates(*candidates, **values):
            return {'type': 'candidate', 'from': 'a', 'to': 'b', 'attempt': 1, 'candidates': list(candidates), **values}

        def candidate(**values):
            return candidates({**self.candidate, **values})

        invalid_messages = {
            # Only an announce can be sent to every device.
            'offer without to': {k: v for k, v in offer().items() if k != 'to'},
            'answer without to': {k: v for k, v in answer().items() if k != 'to'},
            # Ids.
            'empty from': {'type': 'announce', 'from': ''},
            'empty to': {'type': 'announce', 'from': 'a', 'to': ''},
            'sent to itself': {'type': 'announce', 'from': 'a', 'to': 'a'},
            # Attempt number.
            'offer without attempt': {k: v for k, v in offer().items() if k != 'attempt'},
            'answer without attempt': {k: v for k, v in answer().items() if k != 'attempt'},
            'attempt not an integer': offer(attempt='1'),
            'attempt a boolean': offer(attempt=True),
            'attempt a float': offer(attempt=1.0),
            'attempt zero': offer(attempt=0),
            'attempt negative': answer(attempt=-1),
            'announce with attempt': {'type': 'announce', 'from': 'a', 'attempt': 1},
            # Session description.
            'announce with sdp': {'type': 'announce', 'from': 'a', 'sdp': self.sdp},
            'offer with attempt, without sdp': {k: v for k, v in offer().items() if k != 'sdp'},
            'sdp null': offer(sdp=None),
            'sdp without sdp': offer(sdp={'type': 'offer'}),
            'sdp without type': offer(sdp={'sdp': 'v=0'}),
            'sdp text not a string': offer(sdp={'type': 'offer', 'sdp': 42}),
            'sdp with another key': offer(sdp={**self.sdp, 'extra': 'x'}),
            'offer with an answer sdp': offer(sdp=self.answer_sdp),
            'answer with an offer sdp': answer(sdp=self.sdp),
            # Candidates.
            'candidates without to': {k: v for k, v in candidate().items() if k != 'to'},
            'candidates without attempt': {k: v for k, v in candidate().items() if k != 'attempt'},
            'candidates with attempt zero': candidate(attempt=0),
            'candidates without candidates': {k: v for k, v in candidate().items() if k != 'candidates'},
            'candidates not a list': candidates(candidates=self.candidate),
            'no candidates': candidates(),
            'candidate not a dict': candidates('candidate:1 1 udp 1 192.168.1.10 50000 typ host'),
            'candidate without candidate': candidates({k: v for k, v in self.candidate.items() if k != 'candidate'}),
            'candidate without sdpMid': candidates({k: v for k, v in self.candidate.items() if k != 'sdpMid'}),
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
                with self.assertBus([]), self.assertRaises(JsonRpcException) as error:
                    self.signal(message)
                self.assertEqual(error.exception.args[0], 'odoo.exceptions.ValidationError')

    @mute_logger('odoo.http')
    def test_message_size(self):
        """ A message of up to 64 KB is relayed, a bigger one raises and nothing is sent on the bus. """
        self.authenticate('pos_user', 'pos_user')

        def offer(size):
            """ An offer of `size` bytes once serialized (a real one is a few KB). """
            message = {
                'type': 'offer', 'from': self.device_id('a'), 'to': 'b', 'attempt': 1,
                'sdp': {'type': 'offer', 'sdp': ''},
            }
            message['sdp']['sdp'] = 'v' * (size - len(json.dumps(message).encode()))
            return message

        message = offer(64 * 1024)
        with self.assertBus([self.expected(message)]):
            self.signal(message)

        message = offer(64 * 1024 + 1)
        with self.assertBus([]), self.assertRaises(JsonRpcException) as error:
            self.signal(message)
        self.assertEqual(error.exception.args[0], 'odoo.exceptions.ValidationError')

        # The candidates count too: 20 big ones are too much.
        message = {
            'type': 'candidate', 'from': self.device_id('a'), 'to': 'b', 'attempt': 1,
            'candidates': [{**self.candidate, 'candidate': 'c' * 4_000}] * 20,
        }
        with self.assertBus([]), self.assertRaises(JsonRpcException) as error:
            self.signal(message)
        self.assertEqual(error.exception.args[0], 'odoo.exceptions.ValidationError')

    @mute_logger('odoo.http')
    def test_candidates_limit(self):
        """ A message of up to 20 candidates is relayed, a bigger one raises and nothing is sent on the bus. """
        self.authenticate('pos_user', 'pos_user')
        message = {
            'type': 'candidate', 'from': self.device_id('a'), 'to': 'b', 'attempt': 1,
            'candidates': [self.candidate] * 20,
        }
        with self.assertBus([self.expected(message)]):
            self.signal(message)

        message['candidates'].append(self.candidate)
        with self.assertBus([]), self.assertRaises(JsonRpcException) as error:
            self.signal(message)
        self.assertEqual(error.exception.args[0], 'odoo.exceptions.ValidationError')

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
        for case, (login, sender) in cases.items():
            with self.subTest(case=case):
                self.authenticate(login, login)
                with self.assertBus([]), self.assertRaises(JsonRpcException) as error:
                    self.signal({'type': 'announce', 'from': sender()})
                self.assertEqual(error.exception.args[0], 'odoo.exceptions.AccessError')

    def test_sender_id_survives_session_rotation(self):
        """ A device keeps its id and can still send messages after a session rotation. """
        session = self.authenticate('pos_user', 'pos_user')
        a = self.device_id('a')
        old_sid = session.sid
        # What the server does to a session older than SESSION_ROTATION_INTERVAL.
        session_store().rotate(session, self.env, soft=True)
        self.opener.cookies.set('session_id', session.sid, domain=HOST)
        self.assertNotEqual(session.sid, old_sid)
        message = {'type': 'announce', 'from': a}
        with self.assertBus([self.expected(message)]):
            self.signal(message)

    @mute_logger('odoo.http')
    def test_access_rights(self):
        """ Only users who can read the config can signal on its channel. """
        new_test_user(self.env, login='no_pos_user', password='no_pos_user', groups='base.group_user')
        self.authenticate('no_pos_user', 'no_pos_user')
        with self.assertBus([]), self.assertRaises(JsonRpcException) as error:
            self.signal({'type': 'announce', 'from': self.device_id('a')})
        self.assertEqual(error.exception.args[0], 'odoo.exceptions.AccessError')

        self.authenticate(None, None)
        with self.assertBus([]), self.assertRaises(JsonRpcException) as error:
            self.signal({'type': 'announce', 'from': 'a'})
        self.assertEqual(error.exception.args[0], 'odoo.http.session.SessionExpiredException')

    def test_config_isolation(self):
        """ A message is only sent on the channel of its config. """
        other_config = self.env['pos.config'].create({'name': 'Other shop'})
        other_config._ensure_access_token()
        self.authenticate('pos_user', 'pos_user')
        message = {'type': 'announce', 'from': self.device_id('a')}
        with self.assertBus([self.expected(message)]):
            self.signal(message)
        with self.assertBus([self.expected(message, other_config)]):
            self.signal(message, other_config)


@tagged('post_install', '-at_install')
class TestWebrtcRelay(TestPointOfSaleHttpCommon, BusCase):
    """ The server relays the messages between devices on the bus channel of the config, for the
    devices that WebRTC didn't reach. """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.main_pos_config._ensure_access_token()

    def relay(self, sender, message, exclude=(), config=None):
        config = config or self.main_pos_config
        return self.make_jsonrpc_request('/pos/webrtc/relay', {
            'config_id': config.id,
            'sender': sender,
            'message': message,
            'exclude': exclude,
        })

    def expected(self, sender, message, exclude=(), config=None):
        config = config or self.main_pos_config
        payload = {'from': sender, 'message': message, 'exclude': list(exclude)}
        return BusResult((config, "webrtc"), f"WEBRTC_RELAY-{config.id}", payload)

    def device_id(self, name, session=None):
        """ The id of a device `name` running in `session` (default: the current one). """
        session = session or self.session
        return f"{name}.{self.env['pos.config']._get_webrtc_session_tag(session.sid)}"

    def assertRefused(self, exception_name, *args, **kwargs):
        """ Relaying raises `exception_name` and nothing is sent on the bus. """
        with self.assertBus([]), self.assertRaises(JsonRpcException) as error:
            self.relay(*args, **kwargs)
        self.assertEqual(error.exception.args[0], exception_name)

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
                with self.assertBus([self.expected(a, message, exclude)]):
                    self.relay(a, message, exclude)

    @mute_logger('odoo.http')
    def test_reject_invalid_messages(self):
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
                self.assertRefused('odoo.exceptions.ValidationError', sender, message, exclude)

    @mute_logger('odoo.http')
    def test_exclude_limit(self):
        """ Up to 100 devices can be excluded, more raises and nothing is sent on the bus. """
        self.authenticate('pos_user', 'pos_user')
        a = self.device_id('a')
        message = {'type': 'foo'}
        exclude = [f'device{index}.x' for index in range(100)]
        with self.assertBus([self.expected(a, message, exclude)]):
            self.relay(a, message, exclude)

        self.assertRefused('odoo.exceptions.ValidationError', a, message, [*exclude, 'device100.x'])

    @mute_logger('odoo.http')
    def test_id_length(self):
        """ Device ids of up to 64 characters are accepted, a longer one raises and nothing is sent on
        the bus: the size limit only covers the message. """
        self.authenticate('pos_user', 'pos_user')
        message = {'type': 'foo'}
        tag_length = len(self.device_id(''))
        sender = self.device_id('a' * (64 - tag_length))
        long_sender = self.device_id('a' * (65 - tag_length))
        excluded = 'b' * 64
        self.assertEqual(len(sender), 64)
        with self.assertBus([self.expected(sender, message, [excluded])]):
            self.relay(sender, message, [excluded])

        self.assertRefused('odoo.exceptions.ValidationError', long_sender, message)
        self.assertRefused('odoo.exceptions.ValidationError', sender, message, [excluded + 'b'])

    @mute_logger('odoo.http')
    def test_message_size(self):
        """ A message of up to 64 KB is relayed, a bigger one raises and nothing is sent on the bus. """
        self.authenticate('pos_user', 'pos_user')
        a = self.device_id('a')

        def message(size):
            """ A message of `size` bytes once serialized. """
            message = {'type': 'foo', 'data': ''}
            message['data'] = 'x' * (size - len(json.dumps(message).encode()))
            return message

        with self.assertBus([self.expected(a, message(64 * 1024))]):
            self.relay(a, message(64 * 1024))

        self.assertRefused('odoo.exceptions.ValidationError', a, message(64 * 1024 + 1))

    @mute_logger('odoo.http')
    def test_reject_forged_sender(self):
        """ A device can only relay messages from an id of its own session. """
        self.authenticate('pos_user', 'pos_user')
        victim = self.device_id('victim')
        cases = {
            # Seen on the channel of the config, used from another session.
            'id of another user': ('pos_admin', lambda: victim),
            'id of another session of the same user': ('pos_user', lambda: victim),
            'id without session tag': ('pos_user', lambda: 'victim'),
            'own tag not at the end': ('pos_user', lambda: f"{self.device_id('x')}.victim"),
        }
        for case, (login, sender) in cases.items():
            with self.subTest(case=case):
                self.authenticate(login, login)
                self.assertRefused('odoo.exceptions.AccessError', sender(), {'type': 'foo'})

    def test_sender_id_survives_session_rotation(self):
        """ A device keeps its id and can still relay messages after a session rotation. """
        session = self.authenticate('pos_user', 'pos_user')
        a = self.device_id('a')
        old_sid = session.sid
        # What the server does to a session older than SESSION_ROTATION_INTERVAL.
        session_store().rotate(session, self.env, soft=True)
        self.opener.cookies.set('session_id', session.sid, domain=HOST)
        self.assertNotEqual(session.sid, old_sid)
        message = {'type': 'foo'}
        with self.assertBus([self.expected(a, message)]):
            self.relay(a, message)

    @mute_logger('odoo.http')
    def test_access_rights(self):
        """ Only users who can read the config can relay on its channel. """
        new_test_user(self.env, login='no_pos_user', password='no_pos_user', groups='base.group_user')
        self.authenticate('no_pos_user', 'no_pos_user')
        self.assertRefused('odoo.exceptions.AccessError', self.device_id('a'), {'type': 'foo'})

        self.authenticate(None, None)
        self.assertRefused('odoo.http.session.SessionExpiredException', 'a', {'type': 'foo'})

    def test_config_isolation(self):
        """ A message is only relayed on the channel of its config. """
        other_config = self.env['pos.config'].create({'name': 'Other shop'})
        other_config._ensure_access_token()
        self.authenticate('pos_user', 'pos_user')
        a = self.device_id('a')
        message = {'type': 'foo'}
        with self.assertBus([self.expected(a, message)]):
            self.relay(a, message)
        with self.assertBus([self.expected(a, message, config=other_config)]):
            self.relay(a, message, config=other_config)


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
                    if 'WEBRTC_SIGNAL' in notification['message']['type']:
                        signals.append(notification['message'])
                if signals:
                    return signals
        except websocket.WebSocketTimeoutException:
            return signals

    def test_only_users_of_the_config_receive_the_signals(self):
        """ Only a user who can read the config receives its signals, whatever the others ask for. """
        config = self.main_pos_config
        config._ensure_access_token()
        private_channel = f"pos.config_webrtc_{config.id}"
        new_test_user(self.env, login='no_pos_user', password='no_pos_user', groups='base.group_user')
        device = self.connect('pos_user', [private_channel])
        # The customer display and the self order subscribe to the access token.
        customer_display = self.connect(None, [config.access_token])
        public_asking = self.connect(None, [config.access_token, private_channel])
        no_access = self.connect('no_pos_user', [config.access_token, private_channel])
        malformed = self.connect('pos_user', [f"pos.config_webrtc_{config.id}x", "pos.config_webrtc_"])

        message = {'type': 'announce', 'from': 'a.tag'}
        config._webrtc_signal(message, sender_tag='tag')
        self.trigger_notification_dispatching()

        self.assertEqual(
            self.received_signals(device, timeout=5),
            [{'type': f"WEBRTC_SIGNAL-{config.id}", 'payload': message}],
        )
        # The notification was dispatched to every websocket at once.
        for name, ws in [
            ('customer display', customer_display),
            ('public client asking for the channel', public_asking),
            ('user without access', no_access),
            ('malformed channel names', malformed),
        ]:
            with self.subTest(client=name):
                self.assertEqual(self.received_signals(ws, timeout=0.5), [])

    def test_other_config_channel(self):
        """ The WebRTC channel of a config doesn't receive the signals of another config. """
        other_config = self.env['pos.config'].create({'name': 'Other shop'})
        device = self.connect('pos_user', [f"pos.config_webrtc_{other_config.id}"])
        other_device = self.connect('pos_user', [f"pos.config_webrtc_{self.main_pos_config.id}"])

        self.main_pos_config._webrtc_signal({'type': 'announce', 'from': 'a.tag'}, sender_tag='tag')
        self.trigger_notification_dispatching()

        self.assertEqual(len(self.received_signals(other_device, timeout=5)), 1)
        self.assertEqual(self.received_signals(device, timeout=0.5), [])

    def test_missing_config_channel(self):
        """ The channel of a deleted config is ignored, the other channels still work. """
        missing_id = self.env['pos.config'].sudo().search([], order='id desc', limit=1).id + 1
        device = self.connect('pos_user', [
            f"pos.config_webrtc_{missing_id}",
            f"pos.config_webrtc_{self.main_pos_config.id}",
        ])

        self.main_pos_config._webrtc_signal({'type': 'announce', 'from': 'a.tag'}, sender_tag='tag')
        self.trigger_notification_dispatching()

        self.assertEqual(len(self.received_signals(device, timeout=5)), 1)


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
        # Without a capture permission, Chrome ohides the network interfaces from WebRTC: without
        # a route to the internet (e.g. on runbot), the devices would have no address to connect.
        browsers[0]._websocket_request('Browser.grantPermissions', params={
            'permissions': ['audioCapture'],
            'origin': self.base_url(),
        })
        return super()._browser_open(browsers, *args, **kwargs)

    def start_devices(self, *devices, without_webrtc=()):
        """ Open the devices in order and run their tours at the same time.

        :param devices: one `(tour_name, device_id, login)` tuple per device
        :param without_webrtc: ids of the devices whose browser has no WebRTC
        """
        # Open the session beforehand, so that the devices don't try to open it.
        self.main_pos_config.with_user(self.pos_user).open_ui()
        self.main_pos_config.current_session_id.set_opening_control(0, "")
        url = f"{self._get_url()}?debug_webrtc=1"
        # Longer than the default: some devices wait for another one to reload or reconnect.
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
                'ready': f"""odoo.isTourReady({tour_name!r}) && window.posmodel?.webrtc.logger.logs().some(
                    (log) => log.type === "signal" && log.text === "sent announce to all"
                        || log.type === "lifecycle" && log.text === "WebRTC not supported by this browser"
                )""",
            }
            for tour_name, device_id, login in devices
        ), timeout=120)

    def test_webrtc_smaller_first(self):
        """ The smaller id, already open, sends the offer on the other's announce. """
        self.start_devices(
            ('test_webrtc_smaller_first_t1', 'device1', 'pos_user'),
            ('test_webrtc_smaller_first_t2', 'device2', 'pos_admin'),
        )

    def test_webrtc_bigger_first(self):
        """ The bigger id, already open, announces back to the newcomer, which sends the offer. """
        self.start_devices(
            ('test_webrtc_bigger_first_t2', 'device2', 'pos_user'),
            ('test_webrtc_bigger_first_t1', 'device1', 'pos_admin'),
        )

    def test_webrtc_three_devices(self):
        """ Three devices: each pair connects once and each device gets two "Hi". """
        self.start_devices(
            ('test_webrtc_three_t1', 'device1', 'pos_user'),
            ('test_webrtc_three_t2', 'device2', 'pos_admin'),
            ('test_webrtc_three_t3', 'device3', 'pos_user_2'),
        )

    def test_webrtc_leave(self):
        """ A leaving device says bye: the others drop it without retrying and keep talking. """
        self.start_devices(
            ('test_webrtc_leave_t1', 'device1', 'pos_user'),
            ('test_webrtc_leave_t2', 'device2', 'pos_admin'),
            ('test_webrtc_leave_t3', 'device3', 'pos_user_2'),
        )

    def test_webrtc_reload(self):
        """ A reloaded device comes back with a new id, without a ghost of the old one. """
        self.start_devices(
            ('test_webrtc_reload_t1', 'device1', 'pos_user'),
            ('test_webrtc_reload_t2', 'device2', 'pos_admin'),
        )

    def test_webrtc_back_forward_cache(self):
        """ A device back from the back/forward cache reconnects with a new id (cache
        simulated: Chrome never caches the PoS, other browsers might). """
        self.start_devices(
            ('test_webrtc_back_forward_cache_t1', 'device1', 'pos_user'),
            ('test_webrtc_back_forward_cache_t2', 'device2', 'pos_admin'),
        )

    def test_webrtc_announce_again_bigger(self):
        """ The bigger id announcing again keeps its connection: no new offer. """
        self.start_devices(
            ('test_webrtc_announce_again_bigger_t1', 'device1', 'pos_user'),
            ('test_webrtc_announce_again_bigger_t2', 'device2', 'pos_admin'),
        )

    def test_webrtc_announce_again_smaller(self):
        """ The smaller id announcing again keeps its connection: no announce back. """
        self.start_devices(
            ('test_webrtc_announce_again_smaller_t1', 'device1', 'pos_user'),
            ('test_webrtc_announce_again_smaller_t2', 'device2', 'pos_admin'),
        )

    def test_webrtc_server_cut(self):
        """ Devices cut from the server keep talking, and keep their connection once back. """
        self.start_devices(
            ('test_webrtc_server_cut_t1', 'device1', 'pos_user'),
            ('test_webrtc_server_cut_t2', 'device2', 'pos_admin'),
        )

    def test_webrtc_ice_restart(self):
        """ Two ICE restarts keep the same connection and data channel. """
        self.start_devices(
            ('test_webrtc_ice_restart_t1', 'device1', 'pos_user'),
            ('test_webrtc_ice_restart_t2', 'device2', 'pos_admin'),
        )

    def test_webrtc_snooze(self):
        """ An order notification closed on a device closes on the others: over WebRTC, or
        through the server for a device without WebRTC, each handling it once. """
        self.start_devices(
            ('test_webrtc_snooze_t1', 'device1', 'pos_user'),
            ('test_webrtc_snooze_t2', 'device2', 'pos_admin'),
            ('test_webrtc_snooze_t3', 'device3', 'pos_user_2'),
            without_webrtc=('device3',),
        )

    def test_webrtc_alone(self):
        """ A device alone announces itself, and has nobody to talk to. """
        self.start_devices(
            ('test_webrtc_alone', 'device1', 'pos_user'),
        )
