import psycopg2.errors

from odoo import api
from odoo.http import Response
from odoo.modules.registry import Registry
from odoo.tests.common import BaseCase, get_db_name, tagged
from odoo.tools import mute_logger

from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.point_of_sale.controllers.main import PosController


@tagged('-standard', '-at_install', 'post_install', 'database_breaking')
class TestPosSessionConcurrency(BaseCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.registry = Registry(get_db_name())
        with cls.registry.cursor() as cr:
            env = api.Environment(cr, api.SUPERUSER_ID, {})
            cls.user_id = env.ref('base.user_admin').id
            cls.config_id = env['pos.config'].create({'name': 'Concurrent Shop'}).id
        cls.addClassCleanup(cls._remove_config)

    @classmethod
    def _remove_config(cls):
        with cls.registry.cursor() as cr:
            env = api.Environment(cr, api.SUPERUSER_ID, {})
            config = env['pos.config'].browse(cls.config_id)
            sequences = config.order_seq_id | config.order_backend_seq_id
            config.unlink()
            sequences.unlink()

    def setUp(self):
        super().setUp()
        self.addCleanup(self._remove_sessions)

    def _remove_sessions(self):
        with self.registry.cursor() as cr:
            env = api.Environment(cr, api.SUPERUSER_ID, {})
            env['pos.session'].search([('config_id', '=', self.config_id)]).unlink()

    def _load_pos(self, cr):
        env = api.Environment(cr, self.user_id, {})
        with MockRequest(env) as request:
            request.session.uid = self.user_id
            request.render = lambda *args, **kwargs: Response()
            PosController().pos_web(config_id=str(self.config_id))

    def _open_register(self, cr):
        env = api.Environment(cr, self.user_id, {})
        env['pos.config'].browse(self.config_id).open_ui()

    def _open_session_count(self):
        with self.registry.cursor() as cr:
            env = api.Environment(cr, api.SUPERUSER_ID, {})
            return env['pos.session'].search_count([
                ('config_id', '=', self.config_id),
                ('state', '!=', 'closed'),
            ])

    def _assert_late_opening_reuses_session(self, open_late):
        with self.registry.cursor() as late_cr:
            late_env = api.Environment(late_cr, self.user_id, {})
            self.assertFalse(late_env['pos.config'].browse(self.config_id).has_active_session)
            with self.registry.cursor() as first_cr:
                self._load_pos(first_cr)
            with self.assertRaises(psycopg2.errors.SerializationFailure):
                open_late(late_cr)
            late_cr.rollback()
            open_late(late_cr)
        self.assertEqual(self._open_session_count(), 1)

    @mute_logger('odoo.sql_db')
    def test_late_pos_load_reuses_session(self):
        self._assert_late_opening_reuses_session(self._load_pos)

    @mute_logger('odoo.sql_db')
    def test_late_open_register_reuses_session(self):
        self._assert_late_opening_reuses_session(self._open_register)
