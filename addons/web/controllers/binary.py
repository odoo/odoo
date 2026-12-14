# Part of Odoo. See LICENSE file for full copyright and licensing details.

import base64
import json
import logging
import os
import unicodedata
from contextlib import nullcontext

import odoo
from odoo import _, api
from odoo.exceptions import AccessError, UserError
from odoo.http import Controller, request, route
from odoo.http.stream import STATIC_CACHE_LONG, Stream
from odoo.tools import SQL, file_open, file_path, replace_exceptions, str2bool
from odoo.tools.image import image_guess_size_from_field_name

from odoo.addons.base.models.assetsbundle import ANY_UNIQUE

_logger = logging.getLogger(__name__)

BAD_X_SENDFILE_ERROR = """\
Odoo is running with --x-sendfile but is receiving /web/filestore requests.

With --x-sendfile enabled, NGINX should be serving the
/web/filestore route, however Odoo is receiving the
request.

This usually indicates that NGINX is badly configured,
please make sure the /web/filestore location block exists
in your configuration file and that it is similar to:

    location /web/filestore {{
        internal;
        alias {data_dir}/filestore;
    }}
"""


def clean(name):
    return name.replace('\x3c', '')


class Binary(Controller):

    @route('/web/filestore/<path:_path>', type='http', auth='none')
    def content_filestore(self, _path):
        if odoo.tools.config['x_sendfile']:
            # pylint: disable=logging-format-interpolation
            _logger.error(BAD_X_SENDFILE_ERROR.format(
                data_dir=odoo.tools.config['data_dir'],
            ))
        raise request.not_found()

    @route([
        '/web/content',
        '/web/content/<string:xmlid>',
        '/web/content/<string:xmlid>/<string:filename>',
        '/web/content/<int:id>',
        '/web/content/<int:id>/<string:filename>',
        '/web/content/<string:model>/<int:id>/<string:field>',
        '/web/content/<string:model>/<int:id>/<string:field>/<string:filename>',
    ], type='http', auth='public', replica=True)
    # pylint: disable=redefined-builtin,invalid-name
    def content_common(self, xmlid=None, model='ir.attachment', id=None, field='raw',
                       filename=None, filename_field='name', mimetype=None, unique=False,
                       download=False, access_token=None, nocache=False):
        download = str2bool(download)
        with replace_exceptions(UserError, by=request.not_found()):
            record = request.env['ir.binary']._find_record(xmlid, model, id and int(id), access_token, field=field)
            stream = request.env['ir.binary']._get_stream_from(record.with_context(download_attachments=download), field, filename, filename_field, mimetype)
            if request.httprequest.args.get('access_token'):
                stream.public = True

        send_file_kwargs = {'as_attachment': download}
        if unique:
            send_file_kwargs['immutable'] = True
            send_file_kwargs['max_age'] = STATIC_CACHE_LONG
        if nocache:
            send_file_kwargs['max_age'] = None

        return stream.get_response(**send_file_kwargs)

    @route([
        '/web/assets/<string:unique>/<string:filename>'], type='http', auth="public", replica=True)
    def content_assets(self, filename=None, unique=ANY_UNIQUE, nocache=False, assets_params=None):
        env = request.env  # readonly
        assets_params = assets_params or {}
        assert isinstance(assets_params, dict)
        debug_assets = unique == 'debug'
        stream = None
        content_encoding = None
        if filename.endswith('.br'):
            # brotli copies are only served through the url of their bundle
            raise request.not_found()

        if unique in ('any', '%'):
            unique = ANY_UNIQUE
        if unique != 'debug':
            url = env['ir.asset']._get_asset_bundle_url(filename, unique, assets_params)
            assert not '%' in url
            domain = [
                ('public', '=', True),
                ('url', '!=', False),
                ('url', '=like', url),
                ('res_model', '=', 'ir.ui.view'),
                ('res_id', '=', 0),
                ('create_uid', '=', api.SUPERUSER_ID),
            ]
            attachment = env['ir.attachment'].sudo().search(domain, limit=1)
            if attachment:
                stream, content_encoding = self._get_asset_stream(env, attachment, filename)
        if stream is None:
            # try to generate one
            if env.cr.readonly:
                env.cr.rollback()  # reset state to detect newly generated assets
                cursor_manager = env.registry.cursor(readonly=False)
            else:
                # if we don't have a replica, the cursor is not readonly, use the same one to avoid a rollback
                cursor_manager = nullcontext(env.cr)
            with cursor_manager as rw_cr:
                rw_env = api.Environment(rw_cr, env.user.id, request.env.context)
                try:
                    if filename.endswith('.map'):
                        _logger.warning(".map should have been generated through debug assets, (version %s most likely outdated)", unique)
                        raise request.not_found()
                    bundle_name, rtl, asset_type, autoprefix = rw_env['ir.asset']._parse_bundle_name(filename, debug_assets)
                    css = asset_type == 'css'
                    js = asset_type == 'js'
                    binary = asset_type == 'binary'
                    extension = '' if '.' not in filename else filename.split('.')[-1]
                    if binary:
                        asset_type = extension
                    bundle = rw_env['ir.qweb']._get_asset_bundle(
                        bundle_name,
                        css=css,
                        js=js,
                        binary=binary,
                        debug_assets=debug_assets,
                        rtl=rtl,
                        autoprefix=autoprefix,
                        assets_params=assets_params,
                    )
                    # check if the version matches. If not, redirect to the last version
                    if not debug_assets and unique != ANY_UNIQUE and unique != bundle.get_version(asset_type):
                        return request.redirect(bundle.get_link(asset_type))
                    attachment = None
                    if css and bundle.stylesheets:
                        attachment = bundle.css()
                    elif js and bundle.javascripts:
                        attachment = bundle.js()
                    elif binary and bundle.binaries:
                        attachment = bundle.bin(extension)
                    if attachment:
                        stream, content_encoding = self._get_asset_stream(rw_env, attachment, filename)
                except ValueError as e:
                    _logger.warning("Parsing asset bundle %s has failed: %s", filename, e)
                    raise request.not_found() from e
        if stream is None:
            raise request.not_found()
        send_file_kwargs = {'as_attachment': False, 'content_security_policy': None}
        if unique and unique != 'debug':
            send_file_kwargs['immutable'] = True
            send_file_kwargs['max_age'] = STATIC_CACHE_LONG
        if nocache:
            send_file_kwargs['max_age'] = None

        response = stream.get_response(**send_file_kwargs)
        if not debug_assets:
            response.headers.add('Vary', 'Accept-Encoding')
        if content_encoding:
            response.headers['Content-Encoding'] = content_encoding
        return response

    def _get_asset_stream(self, env, attachment, filename):
        """Return the stream of an asset bundle attachment and its content
        encoding: its brotli copy (see ``AssetsBundle._save_brotli_attachment``)
        if it exists and the browser accepts brotli, else the attachment itself.
        """
        if request.httprequest.accept_encodings['br'] > 0:
            brotli_attachment = env['ir.attachment'].sudo().search([
                ('url', '=', attachment.url + '.br'),
                ('public', '=', True),
                ('res_model', '=', 'ir.ui.view'),
                ('res_id', '=', 0),
                ('create_uid', '=', api.SUPERUSER_ID),
            ], limit=1)
            if brotli_attachment:
                stream = env['ir.binary']._get_stream_from(brotli_attachment, 'raw', filename)
                if stream.type == 'path' and odoo.tools.config['x_sendfile']:
                    # the proxy would serve the file without its Content-Encoding
                    stream.data, stream.type = stream.read(), 'data'
                return stream, 'br'
        return env['ir.binary']._get_stream_from(attachment, 'raw', filename), None

    @route([
        '/web/image',
        '/web/image/<string:xmlid>',
        '/web/image/<string:xmlid>/<string:filename>',
        '/web/image/<string:xmlid>/<int:width>x<int:height>',
        '/web/image/<string:xmlid>/<int:width>x<int:height>/<string:filename>',
        '/web/image/<string:model>/<int:id>/<string:field>',
        '/web/image/<string:model>/<int:id>/<string:field>/<string:filename>',
        '/web/image/<string:model>/<int:id>/<string:field>/<int:width>x<int:height>',
        '/web/image/<string:model>/<int:id>/<string:field>/<int:width>x<int:height>/<string:filename>',
        '/web/image/<int:id>',
        '/web/image/<int:id>/<string:filename>',
        '/web/image/<int:id>/<int:width>x<int:height>',
        '/web/image/<int:id>/<int:width>x<int:height>/<string:filename>',
        '/web/image/<int:id>-<string:unique>',
        '/web/image/<int:id>-<string:unique>/<string:filename>',
        '/web/image/<int:id>-<string:unique>/<int:width>x<int:height>',
        '/web/image/<int:id>-<string:unique>/<int:width>x<int:height>/<string:filename>',
    ], type='http', auth='public', replica=True, save_session=False)
    # pylint: disable=redefined-builtin,invalid-name
    def content_image(self, xmlid=None, model='ir.attachment', id=None, field='raw',
                      filename_field='name', filename=None, mimetype=None, unique=False,
                      download=False, width=0, height=0, crop=False, access_token=None,
                      nocache=False):
        download = str2bool(download)
        try:
            record = request.env['ir.binary']._find_record(xmlid, model, id and int(id), access_token, field=field)
            stream = request.env['ir.binary']._get_image_stream_from(
                record.with_context(download_attachments=download), field, filename=filename, filename_field=filename_field,
                mimetype=mimetype, width=int(width), height=int(height), crop=crop,
            )
            if request.httprequest.args.get('access_token'):
                stream.public = True
        except UserError as exc:
            if download:
                raise request.not_found() from exc
            # Use the ratio of the requested field_name instead of "raw"
            if (int(width), int(height)) == (0, 0):
                width, height = image_guess_size_from_field_name(field)
            record = request.env.ref('web.image_placeholder').sudo()
            stream = request.env['ir.binary']._get_image_stream_from(
                record.with_context(download_attachments=download), 'raw', width=int(width), height=int(height), crop=crop,
            )
            stream.public = False

        send_file_kwargs = {'as_attachment': download}
        if unique:
            send_file_kwargs['immutable'] = True
            send_file_kwargs['max_age'] = STATIC_CACHE_LONG
        if nocache:
            send_file_kwargs['max_age'] = None

        return stream.get_response(**send_file_kwargs)

    @route('/web/binary/upload_attachment', type='http', auth="user")
    def upload_attachment(self, model, id, ufile):
        files = request.httprequest.files.getlist('ufile')
        Model = request.env['ir.attachment']
        args = []
        for ufile in files:

            filename = ufile.filename
            if request.httprequest.user_agent.browser == 'safari':
                # Safari sends NFD UTF-8 (where é is composed by 'e' and [accent])
                # we need to send it the same stuff, otherwise it'll fail
                filename = unicodedata.normalize('NFD', ufile.filename)

            try:
                attachment = Model._upload_file(ufile, {
                    'name': filename,
                    'mimetype': ufile.content_type,
                    'res_model': model,
                    'res_id': int(id),
                })
                attachment._post_add_create()
            except AccessError:
                args.append({'error': _("You are not allowed to upload an attachment here.")})
            except Exception:
                args.append({'error': _("Something horrible happened")})
                _logger.exception("Fail to upload attachment %s", ufile.filename)
            else:
                args.append({
                    'filename': clean(filename),
                    'mimetype': attachment.mimetype,
                    'id': attachment.id,
                    'size': attachment.file_size,
                })
        return json.dumps(args)

    @route([
        '/web/binary/company_logo',
        '/logo',
        '/logo.png',
    ], type='http', auth="none", cors="*")
    def company_logo(self, dbname=None, **kw):
        imgname = 'logo'
        imgext = '.png'
        dbname = request.db

        if not dbname:
            response = Stream.from_path('web/static/img/logo.png').get_response()
        else:
            try:
                attachment = request.env(user=request.session.uid or api.SUPERUSER_ID, su=True)['ir.attachment']
                if company_id := (kw or {}).get('company'):
                    company_ids = [int(company_id)]
                else:
                    # keeping a single query
                    company_ids = attachment.env.user._as_query(ordered=False).subselect(SQL('company_id'))
                attachment = attachment.search_fetch([
                    ('res_model', '=', 'res.company'),
                    ('res_field', '=', 'logo_web'),
                    ('res_id', 'in', company_ids),
                ], limit=1)
                if attachment:
                    stream = attachment._to_http_stream()
                    download_ext = '.svg' if '/svg' in attachment.mimetype else imgext
                    stream.download_name = f'{imgname}{download_ext}'
                    stream.public = True
                    response = stream.get_response()
                else:
                    response = Stream.from_path('web/static/img/nologo.png').get_response()
            except Exception:  # noqa: BLE001
                _logger.warning("While retrieving the company logo, using the Odoo logo instead", exc_info=True)
                response = Stream.from_path(f'web/static/img/{imgname}{imgext}').get_response()

        return response

    @route([
        '/web/sign/get_fonts',
        '/web/sign/get_fonts/<string:fontname>',
    ], type='jsonrpc', auth='none')
    def get_fonts(self, fontname=None):
        """This route will return a list of base64 encoded fonts.

        Those fonts will be proposed to the user when creating a signature
        using mode 'auto'.

        :return: base64 encoded fonts
        :rtype: list
        """
        supported_exts = ('.ttf', '.otf', '.woff', '.woff2')
        fonts = []
        fonts_directory = file_path('web/static/fonts/sign')
        if fontname:
            font_path = os.path.join(fonts_directory, fontname)
            with file_open(font_path, 'rb', filter_ext=supported_exts) as font_file:
                font = base64.b64encode(font_file.read())
                fonts.append(font)
        else:
            font_filenames = sorted([fn for fn in os.listdir(fonts_directory) if fn.endswith(supported_exts)])
            for filename in font_filenames:
                with file_open(os.path.join(fonts_directory, filename), 'rb', filter_ext=supported_exts) as font_file:
                    font = base64.b64encode(font_file.read())
                fonts.append(font)
        return fonts
