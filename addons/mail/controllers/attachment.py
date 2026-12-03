# Part of Odoo. See LICENSE file for full copyright and licensing details.

import base64
import binascii
import io
import logging
import zipfile

import psycopg2
from werkzeug.exceptions import NotFound, UnsupportedMediaType

from odoo import _, http
from odoo.exceptions import AccessError, UserError
from odoo.http import request
from odoo.http.stream import content_disposition
from odoo.tools import BinaryBytes, file_open
from odoo.tools.pdf import DependencyError, PdfReadError, extract_page

from odoo.addons.mail.controllers.thread import ThreadController
from odoo.addons.mail.tools.discuss import Store, add_guest_to_context, mail_route

logger = logging.getLogger(__name__)


class AttachmentController(ThreadController):
    def _make_zip(self, name, attachments):
        streams = (request.env['ir.binary']._get_stream_from(record, 'raw') for record in attachments)
        # TODO: zip on-the-fly while streaming instead of loading the
        #       entire zip in memory and sending it all at once.
        stream = io.BytesIO()
        try:
            with zipfile.ZipFile(stream, 'w') as attachment_zip:
                for binary_stream in streams:
                    if not binary_stream:
                        continue
                    attachment_zip.writestr(
                        binary_stream.download_name,
                        binary_stream.read(),
                        compress_type=zipfile.ZIP_DEFLATED
                    )
        except zipfile.BadZipFile:
            logger.exception("BadZipfile exception")

        content = stream.getvalue()
        headers = [
            ('Content-Type', 'zip'),
            ('X-Content-Type-Options', 'nosniff'),
            ('Content-Length', len(content)),
            ('Content-Disposition', content_disposition(name))
        ]
        return request.make_response(content, headers)

    @mail_route("/mail/attachment/upload", methods=["POST"], type="http", auth="public")
    def mail_attachment_upload(self, ufile, thread_id, thread_model, is_pending=False, **kwargs):
        thread = self._get_thread_with_access_for_post(thread_model, thread_id, **kwargs)
        if not thread:
            raise NotFound()
        user, guest = request.env["res.users"]._get_current_persona()
        if thread_model == "discuss.channel" and not user and not guest:
            raise NotFound()
        vals = {
            "name": ufile.filename,
            "raw": ufile.read(),
            "res_id": int(thread_id),
            "res_model": thread_model,
        }
        if company_id := thread._mail_get_companies()[thread.id]:
            vals["company_id"] = company_id.id
        elif cids := request.cookies.get("cids", False):
            active_company_ids = [int(cid) for cid in cids.split("-")]
            company_id = (
                request.env.user.company_id.id
                if request.env.user.company_id.id in active_company_ids
                else active_company_ids[0]
            )
            vals["company_id"] = company_id
        if is_pending and is_pending != "false":
            # Add this point, the message related to the uploaded file does
            # not exist yet, so we use those placeholder values instead.
            vals.update(
                {
                    "res_id": 0,
                    "res_model": "mail.compose.message",
                }
            )
        try:
            # sudo: ir.attachment - posting a new attachment on an accessible thread
            attachment = request.env["ir.attachment"].sudo().create(vals)
            attachment._post_add_create(**kwargs)
            store = Store().add(
                attachment,
                lambda res: (
                    res.from_method("_store_attachment_fields"),
                    res.from_method("_store_ownership_fields"),
                ),
            )
            res = {"data": {"store_data": store, "attachment_id": attachment.id}}
        except AccessError:
            res = {"error": _("You are not allowed to upload an attachment here.")}
        return request.make_json_response(res)

    @mail_route("/mail/attachment/delete", methods=["POST"], type="jsonrpc", auth="public")
    def mail_attachment_delete(self, attachment_id, access_token=None):
        attachment = request.env["ir.attachment"].browse(int(attachment_id)).exists()
        message = request.env["mail.message"].sudo().search(
            [("attachment_ids", "in", attachment.ids)], limit=1)
        if not attachment or not attachment._has_attachments_ownership([access_token]):
            if not attachment or not (
                attachment.has_access("read")
                or (message and message.sudo(False).has_access("read"))
            ):
                user, guest = request.env["res.users"]._get_current_persona()
                if target := user or guest:
                    # Notify from a new cursor, as NotFound rolls the request back.
                    @request.env.cr.postrollback.add
                    def notify_delete():
                        try:
                            with target.env.registry.cursor() as cr:
                                target.with_env(target.env(cr=cr))._bus_send(
                                    "ir.attachment/delete",
                                    {"id": attachment_id},
                                )
                        except psycopg2.Error:
                            logger.warning(
                                "Could not notify the deletion of attachment %s",
                                attachment_id,
                                exc_info=True,
                            )

                raise NotFound()
            raise AccessError(self.env._("You are not allowed to delete this attachment."))
        if message:
            thread = request.env[message.model].browse(message.res_id)
            thread._message_update_content(message, body=message.body, strict=False)  # marks the message edited
        # sudo: ir.attachment: access is validated with _has_attachments_ownership
        attachment.sudo()._delete_and_notify(message)

    @mail_route(['/mail/attachment/zip'], methods=["POST"], type="http", auth="public")
    def mail_attachment_get_zip(self, file_ids, zip_name, **kw):
        """route to get the zip file of the attachments.
        :param file_ids: ids of the files to zip.
        :param zip_name: name of the zip file.
        """
        ids_list = list(map(int, file_ids.split(',')))
        attachments = request.env['ir.attachment'].browse(ids_list)
        attachments.check_access('read')
        return self._make_zip(zip_name, attachments)

    @http.route(
        "/mail/attachment/pdf_first_page/<int:attachment_id>",
        auth="public",
        methods=["GET"],
        readonly=True,
        type="http",
    )
    @add_guest_to_context
    def mail_attachment_pdf_first_page(self, attachment_id, access_token=None):
        """Returns the first page of a pdf."""
        attachment = request.env["ir.attachment"].browse(int(attachment_id)).exists()
        if not attachment or (
            not attachment.has_access("read")
            and not attachment._has_attachments_ownership([access_token])
        ):
            raise request.not_found()
        # sudo: ir.attachment: access check is done above, sudo necessary for guests
        return self._get_pdf_first_page_response(attachment.sudo())

    @mail_route(
        "/mail/attachment/update_thumbnail",
        auth="public",
        methods=["POST"],
        type="jsonrpc",
    )
    def mail_attachement_update_thumbnail(self, attachment_id, thumbnail=None, access_token=None):
        """Updates the thumbnail of an attachment."""
        attachment = request.env["ir.attachment"].browse(int(attachment_id)).exists()
        if not attachment or (
            not attachment.has_access("write")
            and not attachment._has_attachments_ownership([access_token])
        ):
            raise request.not_found()
        # sudo: ir.attachment: access check is done above, sudo necessary for guests
        attachment_sudo = attachment.sudo()
        if attachment_sudo.mimetype != "application/pdf" and not attachment_sudo.mimetype.startswith('video/'):
            raise UserError(request.env._("Only PDF and videos files can have thumbnail."))
        if thumbnail:
            try:
                thumbnail = BinaryBytes(base64.b64decode(thumbnail, validate=True))
            except binascii.Error:
                thumbnail = None
        if not thumbnail:
            with file_open("web/static/img/mimetypes/unknown.svg", "rb") as f:
                thumbnail = BinaryBytes(f.read())
        attachment_sudo.thumbnail = thumbnail
        Store(bus_channel=attachment_sudo).add(attachment_sudo, ["has_thumbnail"])

    def _get_pdf_first_page_response(self, attachment):
        try:
            page_stream = extract_page(attachment, 0)
        except (PdfReadError, DependencyError, UnicodeDecodeError) as e:
            raise UnsupportedMediaType() from e
        if not page_stream:
            raise UnsupportedMediaType()
        content = page_stream.getvalue()
        headers = [
            ("Content-Type", "attachment/pdf"),
            ("X-Content-Type-Options", "nosniff"),
            ("Content-Length", len(content)),
        ]
        if attachment.name:
            headers.append(("Content-Disposition", content_disposition(attachment.name)))
        return request.make_response(content, headers)
