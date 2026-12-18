# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json
from unittest.mock import MagicMock, patch

from odoo.http.session import session_store
from odoo.tests import tagged
from odoo.tests.common import HOST, JsonRpcException, new_test_user
from odoo.tools import mute_logger

from odoo.addons.bus.tests.common import BusCase, BusResult
from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon


@tagged('post_install', '-at_install')
class TestWebrtcRoutes(TestPointOfSaleHttpCommon, BusCase):
    """ The server relays the WebRTC signaling, and the messages WebRTC didn't reach, on the bus channel
    of the config (of its access token for the displays), which only its users subscribe to. """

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

    def display_signal(self, message, access_token=None):
        config = self.main_pos_config
        return self.make_jsonrpc_request('/pos/webrtc/customer_display/signal', {
            'config_id': config.id,
            'identifier': self.IDENTIFIER,
            'access_token': access_token or config.access_token,
            'message': message,
        })

    def expected_customer_display(self, kind, payload, config=None):
        """ The notification of a customer display message, `kind` being 'SIGNAL' or 'RELAY'. """
        config = config or self.main_pos_config
        token = config.access_token
        type_ = f"{token}-WEBRTC_CUSTOMER_DISPLAY_{kind}-{self.IDENTIFIER}"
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

    def sized_offer(self, sender, size):
        """ An offer from `sender` of `size` bytes once serialized (a real one is a few KB). """
        message = {'type': 'offer', 'from': sender, 'to': 'b', 'attempt': 1, 'sdp': {'type': 'offer', 'sdp': ''}}
        message['sdp']['sdp'] = 'v' * (size - len(json.dumps(message).encode()))
        return message

    def webrtc_channel_configs(self, user, channels):
        """ The configs whose signaling channel `user` subscribes to when asking for `channels`. """
        wsrequest = MagicMock()
        wsrequest.session.uid = None if user._is_public() else user.id
        with patch('odoo.addons.bus.models.ir_websocket.wsrequest', new=wsrequest):
            subscribed = self.env['ir.websocket'].with_user(user)._build_bus_channel_list(list(channels))
        return [channel[0] for channel in subscribed if isinstance(channel, tuple) and channel[1] == 'webrtc']

    def test_signal_valid_messages(self):
        """ The valid signaling messages of each type, up to 64 KB and 20 candidates, are relayed as is. """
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
            {'type': 'candidates', 'from': a, 'to': b, 'attempt': 1, 'candidates': [self.candidate]},
            # The browsers may leave the media id, its index or the ICE username unset.
            {'type': 'candidates', 'from': b, 'to': a, 'attempt': 1, 'candidates': [
                {**self.candidate, 'sdpMid': None, 'usernameFragment': None},
                {**self.candidate, 'sdpMLineIndex': None},
            ]},
            # Limits.
            self.sized_offer(a, 64 * 1024),
            {'type': 'candidates', 'from': a, 'to': b, 'attempt': 1, 'candidates': [self.candidate] * 20},
        ]
        for index, message in enumerate(messages):
            with self.subTest(index=index, type=message['type'], to=message.get('to')):
                with self.assertBus([self.expected_signal(message)]):
                    self.signal(message)

    @mute_logger('odoo.http')
    def test_signal_invalid_messages(self):
        """ A signaling message off the protocol, over 64 KB or over 20 candidates, raises and isn't sent. """
        self.authenticate('pos_user', 'pos_user')

        def offer(**values):
            return {'type': 'offer', 'from': 'a', 'to': 'b', 'attempt': 1, 'sdp': self.sdp, **values}

        def answer(**values):
            return {'type': 'answer', 'from': 'b', 'to': 'a', 'attempt': 1, 'sdp': self.answer_sdp, **values}

        def candidates(*candidates, **values):
            return {'type': 'candidates', 'from': 'a', 'to': 'b', 'attempt': 1, 'candidates': list(candidates), **values}

        def candidate(**values):
            return candidates({**self.candidate, **values})

        invalid_messages = {
            'not a dict': 'announce',
            'unknown type': {'type': 'bye', 'from': 'a'},
            'empty from': {'type': 'announce', 'from': ''},
            'to not a string': {'type': 'announce', 'from': 'a', 'to': 42},
            'sent to itself': {'type': 'announce', 'from': 'a', 'to': 'a'},
            # Only an announce can be sent to every device.
            'offer without to': {k: v for k, v in offer().items() if k != 'to'},
            # Attempt number.
            'attempt not an integer': offer(attempt='1'),
            'attempt a boolean': offer(attempt=True),
            'attempt zero': offer(attempt=0),
            # Session description.
            'sdp not a dict': offer(sdp='v=0'),
            'sdp with another key': offer(sdp={**self.sdp, 'extra': 'x'}),
            'sdp text not a string': offer(sdp={'type': 'offer', 'sdp': 42}),
            'offer with an answer sdp': offer(sdp=self.answer_sdp),
            'offer over 64 KB': self.sized_offer('a', 64 * 1024 + 1),
            # Candidates.
            'candidates with attempt zero': candidate(attempt=0),
            'candidates not a list': candidates(candidates=self.candidate),
            'no candidates': candidates(),
            'more than 20 candidates': candidates(*[self.candidate] * 21),
            'candidate with another key': candidate(port=50000),
            'candidate empty': candidate(candidate=''),
            'sdpMid not a string': candidate(sdpMid=0),
            'sdpMLineIndex negative': candidate(sdpMLineIndex=-1),
            'sdpMLineIndex a boolean': candidate(sdpMLineIndex=False),
            'usernameFragment not a string': candidate(usernameFragment=42),
            'one invalid candidate among valid ones': candidates(self.candidate, {**self.candidate, 'candidate': ''}),
            # ICE restart: only an offer can be one, and only with `true`.
            'restart false': offer(restart=False),
            'answer with restart': answer(restart=True),
            'candidates with restart': candidate(restart=True),
            # Unknown keys.
            'announce with an unknown key': {'type': 'announce', 'from': 'a', 'group': 'x'},
            'offer with an unknown key': offer(uid=2),
        }
        for case, message in invalid_messages.items():
            with self.subTest(case=case):
                self.assertRefused('odoo.exceptions.ValidationError', self.signal, message)

    @mute_logger('odoo.http')
    def test_relay_messages(self):
        """ A message of up to 1 MB, 100 excluded devices and 64-character ids is relayed as is; any other raises. """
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

        # The size limit only covers the message.
        with self.assertBus([self.expected_relay(sender, message(1024 * 1024), exclude)]):
            self.relay(sender, message(1024 * 1024), exclude)

        foo = {'type': 'foo'}
        refused = {
            # Sender.
            'sender not a string': (42, foo, []),
            'sender over 64 characters': (long_sender, foo, []),
            # Message.
            'message not a dict': (sender, 'foo', []),
            'type not a string': (sender, {'type': 42}, []),
            'type empty': (sender, {'type': ''}, []),
            'message over 1 MB': (sender, message(1024 * 1024 + 1), []),
            # Devices to exclude.
            'exclude not a list': (sender, foo, 'b.x'),
            'more than 100 excluded devices': (sender, foo, [*exclude, 'device100.x']),
            'excluded id not a string': (sender, foo, [1]),
            'excluded id empty': (sender, foo, ['b.x', '']),
        }
        for case, args in refused.items():
            with self.subTest(case=case):
                self.assertRefused('odoo.exceptions.ValidationError', self.relay, *args)
        # The relay of the customer displays checks its messages the same way.
        self.assertRefused('odoo.exceptions.ValidationError', self.terminal_relay, sender, 'foo')

    @mute_logger('odoo.http')
    def test_reject_forged_sender(self):
        """ A device can only send messages from an id of its own session. """
        self.authenticate('pos_user', 'pos_user')
        victim = self.device_id('victim')
        # Seen on the channel of the config, used from another session of the same user.
        self.authenticate('pos_user', 'pos_user')
        for route in self.ROUTES:
            with self.subTest(route=route):
                self.assertRefused('odoo.exceptions.AccessError', self.send, route, victim)
        # Own tag not at the end.
        self.assertRefused('odoo.exceptions.AccessError', self.send, 'signal', f"{self.device_id('x')}.victim")

    def test_sender_id_survives_session_rotation(self):
        """ A device keeps its id and can still send messages after a session rotation. """
        session = self.authenticate('pos_user', 'pos_user')
        a = self.device_id('a')
        old_sid = session.sid
        # What the server does to a session older than SESSION_ROTATION_INTERVAL.
        session_store().rotate(session, self.env, soft=True)
        self.opener.cookies.set('session_id', session.sid, domain=HOST)
        self.assertNotEqual(session.sid, old_sid)
        with self.assertBus([self.expected('signal', a)]):
            self.send('signal', a)

    @mute_logger('odoo.http')
    def test_access_rights(self):
        """ Only users who can read the config can send messages on its channel. """
        new_test_user(self.env, login='no_pos_user', password='no_pos_user', groups='base.group_user')
        self.authenticate('no_pos_user', 'no_pos_user')
        a = self.device_id('a')
        for route in self.ROUTES:
            with self.subTest(route=route, user='no_pos_user'):
                self.assertRefused('odoo.exceptions.AccessError', self.send, route, a)
        self.authenticate(None, None)
        for route in self.ROUTES:
            with self.subTest(route=route, user='public'):
                self.assertRefused('odoo.http.session.SessionExpiredException', self.send, route, 'a')

    def test_config_isolation(self):
        """ A message is only sent on the channel of its config. """
        other_config = self.env['pos.config'].create({'name': 'Other shop'})
        other_config._ensure_access_token()
        self.authenticate('pos_user', 'pos_user')
        a = self.device_id('a')
        for route in self.ROUTES:
            with self.subTest(route=route), self.assertBus([self.expected(route, a, other_config)]):
                self.send(route, a, other_config)

    @mute_logger('odoo.http')
    def test_customer_display_signal_roles(self):
        """ A customer display signals with the access token to the terminal it names, marked as a customer display. """
        self.authenticate(None, None)
        announce = {'type': 'announce', 'from': 'display'}
        expected = {**announce, 'role': 'customer_display'}
        with self.assertBus([self.expected_customer_display('SIGNAL', expected)]):
            self.display_signal(announce)

        refused = {
            'wrong access token': ('werkzeug.exceptions.Unauthorized', announce, 'wrong'),
            # Only the server sets the role.
            'role in the message': ('odoo.exceptions.ValidationError', {**announce, 'role': 'terminal'}, None),
        }
        for case, (exception_name, message, access_token) in refused.items():
            with self.subTest(case=case):
                self.assertRefused(exception_name, self.display_signal, message, access_token=access_token)

    def test_signal_channel_access(self):
        """ Only the users who can read the config subscribe to its signaling channel, whatever they ask for. """
        config = self.main_pos_config
        other_config = self.env['pos.config'].create({'name': 'Other shop'})
        private_channel = f"pos.config_webrtc_{config.id}"
        missing_id = self.env['pos.config'].sudo().search([], order='id desc', limit=1).id + 1
        no_pos_user = new_test_user(self.env, login='no_pos_user', groups='base.group_user')
        public_user = self.env.ref('base.public_user')
        cases = {
            # The channel of a deleted config is ignored, the other channels still work.
            'device': (self.pos_user, [f"pos.config_webrtc_{missing_id}", private_channel], [config]),
            # The customer display and the self order subscribe to the access token, not to the channel.
            'public client asking for the channel': (public_user, [config.access_token, private_channel], []),
            'user without access': (no_pos_user, [config.access_token, private_channel], []),
            'malformed channel names': (self.pos_user, [f"pos.config_webrtc_{config.id}x", "pos.config_webrtc_"], []),
            'device of another config': (self.pos_user, [f"pos.config_webrtc_{other_config.id}"], [other_config]),
        }
        for case, (user, channels, configs) in cases.items():
            with self.subTest(case=case):
                self.assertEqual(self.webrtc_channel_configs(user, channels), configs)


@tagged('post_install', '-at_install', 'is_tour')
class TestWebrtcUi(TestPointOfSaleHttpCommon):
    """ Devices of the same PoS, each one in its own browser, connect and talk.
    Their ids are fixed by `patchWebrtcForTests`, so that the tours know which one offers. """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # A third cashier, for the device T3.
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
        url = self._get_url()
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
        ))

    def test_webrtc_devices(self):
        """ Each pair connects once, a leaving one is dropped without retrying, a connection survives an ICE restart. """
        # Three devices: whichever is open first, each one gets one "Hello" from each other one.
        self.start_devices(
            ('test_webrtc_devices_t2', 'device2', 'pos_admin'),
            ('test_webrtc_devices_t1', 'device1', 'pos_user'),
            ('test_webrtc_devices_t3', 'device3', 'pos_user_2'),
        )

    def test_webrtc_snooze(self):
        """ An order notification closed on a device closes on a device without WebRTC, through the server. """
        self.start_devices(
            ('test_webrtc_snooze_t1', 'device1', 'pos_user'),
            ('test_webrtc_snooze_t3', 'device3', 'pos_user_2'),
            without_webrtc=('device3',),
        )
