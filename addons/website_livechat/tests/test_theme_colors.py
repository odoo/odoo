# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import tagged

from .common import TestLivechatCommon


@tagged("-at_install", "post_install")
class TestWebsiteLivechatThemeColors(TestLivechatCommon):
    def setUp(self):
        super().setUp()
        website = self.env.ref("base.default_website")
        self.env["website.assets"].with_context(website_id=website.id).make_scss_customization(
            "/website/static/src/scss/options/colors/user_color_palette.scss",
            {"o-color-1": "#112233", "o-color-2": "#445566"},
        )

    def test_theme_colors_unless_custom(self):
        infos = self.livechat_channel._get_channel_infos()
        self.assertEqual(infos["primary_color"], "#112233")
        self.assertEqual(infos["secondary_color"], "#445566")
        self.livechat_channel.primary_color = "#000000"
        infos = self.livechat_channel._get_channel_infos()
        self.assertEqual(infos["primary_color"], "#000000")
        self.assertEqual(infos["secondary_color"], "#445566")
