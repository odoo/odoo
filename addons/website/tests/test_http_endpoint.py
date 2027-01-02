from unittest.mock import patch

from odoo.tests import HttpCase, tagged


@tagged('-at_install', 'post_install')
class TestHttpEndPoint(HttpCase):

    def test_can_clear_routing_map_during_render(self):
        """
        The routing map might be cleared while rendering a qweb view.
        For example, if an asset bundle is regenerated the old one is unlinked,
        which causes a cache clearing.
        This test ensures that the rendering still works, even in this case.
        On readonly routes however, a ``ReadOnlySqlTransaction`` error may still get logged.
        """
        layout_view = self.env.ref('website.layout')
        self.env['ir.ui.view'].create({
            'name': "Add cache clear to Layout",
            'type': 'qweb',
            'mode': 'extension',
            'inherit_id': layout_view.id,
            'arch_db': """
                <div id="wrapwrap" position="before">
                    <t t-out="website.env.transaction.invalidate_ormcache('routing')"/>
                </div>
            """,
        })
        with patch.object(
            self.env.transaction.__class__,
            'invalidate_ormcache',
            autospec=True,
            side_effect=self.env.transaction.__class__.invalidate_ormcache,
        ) as mock:
            res = self.url_open('/web/login')
            res.raise_for_status()
            self.assertTrue(any('routing' in call.args for call in mock.call_args_list))

    def test_redirect_double_slash(self):
        res = self.url_open('/test_http//greeting', allow_redirects=False)
        self.assertIn(res.status_code, (301, 308))
        self.assertURLEqual(res.headers.get('Location'), '/test_http/greeting')

    def test_404(self):
        # the main purpose of this test is to cover the _serve_db handle_error
        self.url_open('/not_found')
