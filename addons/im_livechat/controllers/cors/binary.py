# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.http import route

from odoo.addons.web.controllers.binary import Binary


class LivechatBinaryController(Binary):
    @route("/im_livechat/cors/web_content/<int:attachment_id>", type="http", auth="force_guest", save_session=False, cors="*", readonly=True)
    def cors_web_content(self, guest_token, attachment_id, access_token=None, filename=None, unique=False, download=False):
        """Like /web/content, but allows CORS, so that the livechat on other
        websites can read attachments."""
        return self.content_common(id=attachment_id, filename=filename, unique=unique, download=download, access_token=access_token)
