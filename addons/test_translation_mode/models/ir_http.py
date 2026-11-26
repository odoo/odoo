import io
from typing import TypeVar

from werkzeug.datastructures import FileStorage

from odoo import models
from odoo.http import request

from odoo.addons.test_translation_mode.tools.markers import (
    is_text_mimetype,
    strip_markers,
    strip_markers_from_document,
    strip_markers_from_file,
)
from odoo.addons.test_translation_mode.tools.mode import (
    is_document_request,
    is_translate_debug,
)

V = TypeVar('V')


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    def _get_debug_modes(self):
        return super()._get_debug_modes() | {'translate'}

    @classmethod
    def _handle_debug(cls):
        # Only internal users turn translate mode on. It makes the server index the .pot and .po files of the
        # modules, from routes that are public (see controllers/resolve.py).
        # A session already in translate mode keeps it after logging out, e.g. in the attendance kiosk.
        was_in_translate_mode = is_translate_debug(request.session.debug)
        super()._handle_debug()
        if was_in_translate_mode or not is_translate_debug(request.session.debug):
            return
        # The user of the session, as routes with auth='none' (e.g. /web/login) have no user in their environment.
        uid = request.session.uid
        if not uid or not request.env['res.users'].sudo().browse(uid)._is_internal():
            request.session.debug = ','.join(mode for mode in request.session.debug.split(',') if mode != 'translate')

    @classmethod
    def _dispatch(cls, endpoint):
        # The browser builds part of the files it downloads (e.g. the column labels of an export) from marked views.
        # Stripped in any mode: a tab opened in translate mode still posts marked texts once it is turned off.
        if is_document_request():
            request.params = {key: _strip_param(value) for key, value in request.params.items()}
        return super()._dispatch(endpoint)

    @classmethod
    def _post_dispatch(cls, response):
        # Files built on the fly from translated texts (e.g. an .ics file), whatever their route.
        if is_translate_debug(request.session.debug):
            _strip_file_response(response)
        super()._post_dispatch(response)


def _strip_param(value: V) -> V:  # noqa: UP047
    """Remove the markers from a posted value: a string, or a text file, like the JSON of a pivot table."""
    if not isinstance(value, FileStorage):
        return strip_markers(value)
    if not is_text_mimetype(value.mimetype or ''):
        return value
    stripped = strip_markers_from_file(value.read(), value.mimetype)
    if stripped is None:
        # Rewound for the controller, which would read an empty file otherwise.
        value.stream.seek(0)
        return value
    return FileStorage(
        stream=io.BytesIO(stripped),
        filename=value.filename,
        name=value.name,
        content_type=value.content_type,
    )


def _strip_file_response(response) -> None:
    """Remove the markers from a file sent for download (``Content-Disposition: attachment``).

    Files sent from storage (e.g. attachments) are streamed, and never hold markers (see ir_attachment.py).
    """
    disposition = response.headers.get('Content-Disposition', '')
    if disposition.split(';', 1)[0].strip().lower() != 'attachment':
        return
    if response.direct_passthrough or response.is_streamed:
        return
    stripped = strip_markers_from_document(response.get_data(), response.mimetype)
    if stripped is not None:
        response.set_data(stripped)
