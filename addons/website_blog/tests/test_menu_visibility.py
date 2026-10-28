# Part of Odoo. See LICENSE file for full copyright and licensing details.

from .common import TestWebsiteBlogCommon


class TestBlogMenuVisibility(TestWebsiteBlogCommon):

    def test_blog_menu_visible_to_designer(self):
        """Designers should see the Configuration menu with Blog submenu but not admin-only items."""
        IrUiMenu = self.env['ir.ui.menu']
        config_menu = self.env.ref('website.menu_website_global_configuration')
        blog_menu = self.env.ref('website_blog.menu_website_blog_root_global')
        settings_menu = self.env.ref('website.menu_website_website_settings')

        visible_ids = IrUiMenu.with_user(self.user_blogmanager)._visible_menu_ids()

        self.assertIn(config_menu.id, visible_ids, "Designer should see the Configuration menu")
        self.assertIn(blog_menu.id, visible_ids, "Designer should see the Blog submenu")
        self.assertNotIn(settings_menu.id, visible_ids, "Designer should not see admin-only Settings menu")
