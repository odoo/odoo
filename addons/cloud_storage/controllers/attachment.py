# Part of Odoo. See LICENSE file for full copyright and licensing details.

import requests
from werkzeug.exceptions import BadGateway
from werkzeug.wsgi import ClosingIterator

from odoo import _, http
from odoo.exceptions import AccessError, MissingError
from odoo.http import Response, request
from odoo.tools import str2bool
from odoo.tools.misc import replace_exceptions
from odoo.addons.mail.controllers.attachment import AttachmentController
from odoo.addons.mail.tools.discuss import mail_route


CLOUD_STREAM_CHUNK_SIZE = 64 * 1024


class CloudAttachmentController(AttachmentController):
    def _make_zip(self, name, attachments):
        # ZIP files need the attachment bytes rather than a cloud redirect.
        return super()._make_zip(name, attachments.with_context(cloud_storage_force_download=True))

    @mail_route()
    def mail_attachment_upload(self, ufile, thread_id, thread_model, is_pending=False, **kwargs):
        is_cloud_storage = kwargs.get('cloud_storage')
        if (is_cloud_storage and not request.env['ir.config_parameter'].sudo().get_str('cloud_storage_provider')):
            return request.make_json_response({
                'error': _('Cloud storage configuration has been changed. Please refresh the page.')
            })

        response = super().mail_attachment_upload(ufile, thread_id, thread_model, is_pending, **kwargs)

        if not is_cloud_storage:
            return response

        data = response.json
        if data.get("error"):
            return response

        # append upload url to the response to allow the client to directly
        # upload files to the cloud storage
        attachment = request.env["ir.attachment"].browse(data["data"]["attachment_id"]).sudo()
        data["upload_info"] = attachment._generate_cloud_storage_upload_info()
        return request.make_json_response(data)

    @http.route(
        "/cloud_storage/cors/attachment/text/<int:attachment_id>",
        type="http",
        auth="public",
        cors="*",
        readonly=True,
        save_session=False,
    )
    def cloud_storage_cors_attachment_text(self, attachment_id, access_token=None, head=False, **kwargs):
        """Serve the text of a cloud attachment to pages of other websites,
        such as the livechat.

        :param int attachment_id: ID of the attachment
        :param str access_token: The access token to the attachment
        :param bool head: Only send the first bytes, for the thumbnail
        """
        with replace_exceptions(AccessError, MissingError, by=request.not_found()):
            attachment = request.env["ir.binary"]._find_record(
                res_model="ir.attachment",
                res_id=int(attachment_id),
                access_token=access_token,
                field="raw",
            )
        if attachment.mimetype not in self.SUPPORTED_TEXT_MIMETYPES:
            raise request.not_found()
        if not (info := attachment._get_download_info()):
            raise request.not_found()
        is_thumbnail = str2bool(head, False)
        try:
            cloud_response = requests.get(
                info["url"],
                headers={"Range": f"bytes=0-{self.TEXTUAL_THUMBNAIL_SIZE - 1}"} if is_thumbnail else {},
                stream=True,
                timeout=10,
            )
            cloud_response.raise_for_status()
        except requests.RequestException as e:
            raise BadGateway() from e
        headers = [
            ("Content-Type", "text/plain; charset=utf-8"),
            ("Content-Security-Policy", "default-src 'none'; sandbox;"),
            ("X-Content-Type-Options", "nosniff"),
            ("Cache-Control", "private"),
        ]
        if is_thumbnail:
            # only read the first bytes
            with cloud_response:
                content = next(cloud_response.iter_content(self.TEXTUAL_THUMBNAIL_SIZE), b"")
            return request.make_response(content, headers)
        return Response(
            ClosingIterator(cloud_response.iter_content(CLOUD_STREAM_CHUNK_SIZE), cloud_response.close),
            headers=headers,
            direct_passthrough=True,
        )
