# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re
import requests

from werkzeug.urls import url_parse

from odoo import api, models
from odoo.tools import BinaryBytes, file_open
from odoo.addons.base.models.assetsbundle import EXTENSIONS

_match_asset_file_url_regex = re.compile(r"^(/_custom(?:_draft)?/([^/]+))?/(\w+)/([/\w]+\.\w+)$")


class WebsiteAssets(models.AbstractModel):
    _name = 'website.assets'
    _description = 'Assets Utils'

    @api.model
    def reset_asset(self, url, bundle, draft=False):
        """
        Delete the potential customizations made to a given (original) asset.

        Params:
            url (str): the URL of the original asset (scss / js) file

            bundle (str):
                the name of the bundle in which the customizations to delete
                were made
        """
        if draft and self._get_custom_attachment(self._make_custom_asset_url(url, bundle)):
            # the draft has to replace the live customization by the original
            content = self._get_content_from_url(url).decode()
            return self.save_asset(url, bundle, content, url.rpartition('.')[2], draft=True)
        custom_url = self._make_custom_asset_url(url, bundle, draft)

        # Simply delete the attachement which contains the modified scss/js file
        # and the xpath view which links it
        self._get_custom_attachment(custom_url).unlink()
        self._get_custom_asset(custom_url).unlink()

    @api.model
    def save_asset(self, url, bundle, content, file_type, draft=False):
        """
        Customize the content of a given asset (scss / js).

        Params:
            url (src):
                the URL of the original asset to customize (whether or not the
                asset was already customized)

            bundle (src):
                the name of the bundle in which the customizations will take
                effect

            content (src): the new content of the asset (scss / js)

            file_type (src):
                either 'scss' or 'js' according to the file being customized
        """
        custom_url = self._make_custom_asset_url(url, bundle, draft)
        raw = (content or "\n").encode("utf-8")

        # Check if the file to save had already been modified
        custom_attachment = self._get_custom_attachment(custom_url)
        if custom_attachment:
            # If it was already modified, simply override the corresponding
            # attachment content
            custom_attachment.write({"raw": raw})
            self.env.transaction.invalidate_ormcache('assets')
        else:
            # If not, create a new attachment to copy the original scss/js file
            # content, with its modifications
            new_attach = {
                'name': url.split("/")[-1],
                'type': "binary",
                'mimetype': 'text/javascript' if file_type == 'js' else 'text/css' if url.endswith('.css') else 'text/scss',
                'raw': raw,
                'url': custom_url,
                **self._add_website_id({}),
            }
            self.env["ir.attachment"].create(new_attach)

            # Create an asset with the new attachment
            IrAsset = self.env['ir.asset']
            new_asset = {
                'path': custom_url,
                'target': url,
                'directive': 'replace',
                **self._add_website_id({}),
            }
            target_asset = self._get_custom_asset(url)
            if target_asset:
                new_asset['name'] = target_asset.name + ' override'
                new_asset['bundle'] = target_asset.bundle
                new_asset['sequence'] = target_asset.sequence
            else:
                new_asset['name'] = '%s: replace %s' % (bundle, custom_url.split('/')[-1])
                new_asset['bundle'] = IrAsset._get_related_bundle(url, bundle)
            IrAsset.create(new_asset)

    @api.model
    def _get_content_from_url(self, url, url_info=None, custom_attachments=None):
        """
        Fetch the content of an asset (scss / js) file. That content is either
        the one of the related file on the disk or the one of the corresponding
        custom ir.attachment record.

        Params:
            url (str): the URL of the asset (scss / js) file/ir.attachment

            url_info (dict, optional):
                the related url info (see _get_data_from_url) (allows to optimize
                some code which already have the info and do not want this
                function to re-get it)

            custom_attachments (ir.attachment(), optional):
                the related custom ir.attachment records the function might need
                to search into (allows to optimize some code which already have
                that info and do not want this function to re-get it)

        Returns:
            utf-8 encoded content of the asset (scss / js)
        """
        if url_info is None:
            url_info = self._get_data_from_url(url)

        if url_info["customized"]:
            # If the file is already customized, the content is found in the
            # corresponding attachment
            attachment = None
            if custom_attachments is None:
                attachment = self._get_custom_attachment(url)
            else:
                attachment = custom_attachments.filtered(lambda r: r.url == url)
            return attachment.raw

        # If the file is not yet customized, the content is found by reading
        # the local file
        with file_open(url.strip('/'), 'rb', filter_ext=EXTENSIONS) as f:
            return BinaryBytes(f.read(), filename=f.name or '')

    @api.model
    def _get_data_from_url(self, url):
        """
        Return information about an asset (scss / js) file/ir.attachment just by
        looking at its URL.

        Params:
            url (str): the url of the asset (scss / js) file/ir.attachment

        Returns:
            dict:
                module (str): the original asset's related app

                resource_path (str):
                    the relative path to the original asset from the related app

                customized (bool): whether the asset is a customized one or not

                bundle (str):
                    the name of the bundle the asset customizes (False if this
                    is not a customized asset)
        """
        m = _match_asset_file_url_regex.match(url)
        if not m:
            return False
        return {
            'module': m.group(3),
            'resource_path': m.group(4),
            'customized': bool(m.group(1)),
            'bundle': m.group(2) or False
        }

    @api.model
    def _make_custom_asset_url(self, url, bundle_xmlid, draft=False):
        """
        Return the customized version of an asset URL, that is the URL the asset
        would have if it was customized.

        Params:
            url (str): the original asset's url
            bundle_xmlid (str): the name of the bundle the asset would customize

        Returns:
            str: the URL the given asset would have if it was customized in the
                 given bundle
        """
        return f"/_custom{'_draft' if draft else ''}/{bundle_xmlid}{url}"

    @api.model
    def make_scss_customization(self, url, values, draft=False):
        """
        Makes a scss customization of the given file. That file must
        contain a scss map including a line comment containing the word 'hook',
        to indicate the location where to write the new key,value pairs.

        Params:
            url (str):
                the URL of the scss file to customize (supposed to be a variable
                file which will appear in the assets_frontend bundle)

            values (dict):
                key,value mapping to integrate in the file's map (containing the
                word hook). If a key is already in the file's map, its value is
                overridden.
        """
        if not self.env.website and (host_id := self.env.context.get('host_id')):
            self = self.with_context(website_id=host_id)  # noqa: PLW0642

        IrAttachment = self.env['ir.attachment']
        if 'color-palettes-name' in values:
            self.reset_asset('/website/static/src/scss/options/colors/user_color_palette.scss', 'web.assets_frontend', draft)
            self.reset_asset('/website/static/src/scss/options/colors/user_gray_color_palette.scss', 'web.assets_frontend', draft)
            # Do not reset all theme colors for compatibility (not removing alpha -> epsilon colors)
            self.make_scss_customization('/website/static/src/scss/options/colors/user_theme_color_palette.scss', {
                'success': 'null',
                'info': 'null',
                'warning': 'null',
                'danger': 'null',
            }, draft)
            # Also reset gradients which are in the "website" values palette
            preset_gradients = {f'o-cc{cc}-bg-gradient': 'null' for cc in range(1, 6)}
            self.make_scss_customization('/website/static/src/scss/options/user_values.scss', {
                'menu-gradient': 'null',
                'menu-secondary-gradient': 'null',
                'footer-gradient': 'null',
                'copyright-gradient': 'null',
                'breadcrumb-gradient': 'null',
                **preset_gradients,
            }, draft)

        delete_attachment_id = values.pop('delete-font-attachment-id', None)
        # The live website uses the font until the draft is published, so its
        # files are kept.
        if delete_attachment_id and not draft:
            delete_attachment_id = int(delete_attachment_id)
            IrAttachment.search([
                '|', ('id', '=', delete_attachment_id),
                ('original_id', '=', delete_attachment_id),
                ('name', 'like', 'google-font'),
            ]).unlink()

        google_local_fonts = values.get('google-local-fonts')
        if google_local_fonts and google_local_fonts != 'null':
            # "('font_x': 45, 'font_y': '')" -> {'font_x': '45', 'font_y': ''}
            google_local_fonts = dict(re.findall(r"'([^']+)': '?(\d*)", google_local_fonts))
            # Google is serving different font format (woff, woff2, ttf, eot..)
            # based on the user agent. We need to get the woff2 as this is
            # supported by all the browers we support.
            session = requests.Session()
            session.headers['user-agent'] = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/101.0.4951.41 Safari/537.36'
            for font_name in google_local_fonts:
                if google_local_fonts[font_name]:
                    google_local_fonts[font_name] = int(google_local_fonts[font_name])
                else:
                    font_family_attachments = IrAttachment
                    font_content = session.get(
                        f'https://fonts.googleapis.com/css?family={font_name}:100,100i,200,200i,300,300i,400,400i,500,500i,600,600i,700,700i,800,800i,900,900i&display=swap',
                        timeout=5,
                    ).content.decode()

                    # Variable fonts use the same file for all weights, so store it once to avoid duplicate attachments.
                    # Without this we would create duplicate attachments and slows website (e.g. Montserrat font create 10 attachemnts not 90).
                    attachment_by_url = {}

                    def fetch_google_font(src):
                        statement = src.group()
                        url, font_format = re.match(r'src: url\(([^\)]+)\) (.+)', statement).groups()
                        # https://fonts.gstatic.com/s/modak/v18/EJRYQgs1XtIEskMB-hRp7w.woff2
                        # -> s-modak-v18-EJRYQgs1XtIEskMB-hRp7w.woff2
                        name = url_parse(url).path.lstrip('/').replace('/', '-')
                        attachment = attachment_by_url.get(url)
                        if not attachment:
                            req = session.get(url, timeout=5)
                            attachment = attachment_by_url[url] = IrAttachment.create({
                                'name': f'google-font-{name}',
                                'type': 'binary',
                                'raw': BinaryBytes(req.content),
                                'public': True,
                            })
                            nonlocal font_family_attachments
                            font_family_attachments += attachment
                        return 'src: url(/web/content/%s/%s) %s' % (
                            attachment.id,
                            name,
                            font_format,
                        )

                    font_content = re.sub(r'src: url\(.+\)', fetch_google_font, font_content)

                    attach_font = IrAttachment.create({
                        'name': f'{font_name} (google-font)',
                        'type': 'binary',
                        'raw': BinaryBytes(font_content.encode()),
                        'mimetype': 'text/css',
                        'public': True,
                    })
                    google_local_fonts[font_name] = attach_font.id
                    # That field is meant to keep track of the original
                    # image attachment when an image is being modified (by the
                    # website builder for instance). It makes sense to use it
                    # here to link font family attachment to the main font
                    # attachment. It will ease the unlink later.
                    font_family_attachments.original_id = attach_font.id

            # {'font_x': 45, 'font_y': 55} -> "('font_x': 45, 'font_y': 55)"
            values['google-local-fonts'] = str(google_local_fonts).replace('{', '(').replace('}', ')')

        custom_url = self._make_custom_asset_url(url, 'web.assets_frontend')
        custom_url_draft = self._make_custom_asset_url(url, 'web.assets_frontend', draft)

        updatedFileContent = (
            (draft and self._get_content_from_url(custom_url_draft))
            or self._get_content_from_url(custom_url)
            or self._get_content_from_url(url)
        )

        updatedFileContent = updatedFileContent.decode('utf-8')
        for name, value in values.items():
            # Protect variable names so they cannot be computed as numbers
            # on SCSS compilation (e.g. var(--700) => var(700)).
            if isinstance(value, str):
                value = re.sub(
                    r"var\(--([0-9]+)\)",
                    lambda matchobj: "var(--#{" + matchobj.group(1) + "})",
                    value)
            pattern = "'%s': %%s,\n" % name
            regex = re.compile(pattern % ".+")
            replacement = pattern % value
            if regex.search(updatedFileContent):
                updatedFileContent = re.sub(regex, replacement, updatedFileContent)
            else:
                updatedFileContent = re.sub(r'^( *)(.*hook.*)', r'\1%s\1\2' % replacement, updatedFileContent, count=1, flags=re.MULTILINE)

        self.save_asset(url, 'web.assets_frontend', updatedFileContent, 'scss', draft)

    @api.model
    def _get_custom_attachment(self, custom_url, op='='):
        """
        Fetch the ir.attachment record related to the given customized asset.

        Params:
            custom_url (str): the URL of the customized asset
            op (str, default: '='): the operator to use to search the records

        Returns:
            ir.attachment()
        Only return the attachments related to the current website.
        """
        assert op in ('in', '='), 'Invalid operator'
        if self.env.user.has_group('website.group_website_designer'):
            self = self.sudo()
        res = self.env['ir.attachment'].search([('url', op, custom_url), ('website_id', '=', self.env.website.id)])
        # It is guaranteed that the attachment we are looking for has a website_id.
        # When we serve an attachment we normally serve the ones which have the right website_id
        # or no website_id at all (which means "available to all websites", of
        # course if they are marked "public"). But this does not apply in this
        # case of customized asset files.
        return res

    @api.model
    def _get_custom_asset(self, custom_url):
        """
        Fetch the ir.asset record related to the given customized asset (the
        inheriting view which replace the original asset by the customized one).

        Params:
            custom_url (str): the URL of the customized asset

        Returns:
            ir.asset()
        Return the views related to the current website.
        """
        url = custom_url[1:] if custom_url.startswith(('/', '\\')) else custom_url
        res = self.env['ir.asset'].search([('path', 'like', url)])
        return res.filter_duplicate()

    @api.model
    def _add_website_id(self, values):
        values['website_id'] = self.env.website.id
        return values

    @api.model
    def _get_draft_attachments(self, website_id):
        return self.env['ir.attachment'].search([
            ('url', 'like', '/_custom_draft/'),
            ('website_id', '=', website_id),
        ])

    @api.model
    def _get_draft_assets(self, website_id):
        """ Return the assets whose active state is changed by the draft. """
        return self.env['ir.asset'].with_context(active_test=False).search([
            ('website_id', '=', website_id),
            ('active_draft', '!=', -1),
        ])

    @api.model
    def _split_draft_url(self, draft_url):
        """ Return the bundle and the original URL of a draft asset. """
        _, _, bundle, url = draft_url.split('/', 3)
        return bundle, f'/{url}'

    @api.model
    def _website_version_capture(self, version):
        """ Save the customized files the draft is about to change. The
        copies belong to the version, so they are deleted with it. """
        WebsiteAssets = self.with_context(website_id=version.website_id.id)
        vals_list = []
        for draft in self._get_draft_attachments(version.website_id.id):
            bundle, url = self._split_draft_url(draft.url)
            custom_url = self._make_custom_asset_url(url, bundle)
            attachment = WebsiteAssets._get_custom_attachment(custom_url).sudo()
            attachment_url = False
            if attachment:
                attachment_url = f'/_custom_version/{version.id}/{bundle}{url}'
                attachment.copy({'url': attachment_url, 'res_model': version._name, 'res_id': version.id})
            vals_list.append({
                'res_model': self._name,
                'res_url': custom_url,
                'value': {'url': url, 'bundle': bundle, 'attachment_url': attachment_url},
            })
        return vals_list

    @api.model
    def _website_version_restore(self, lines):
        for line in lines:
            value = line.value
            Attachment = self.env['ir.attachment'].sudo()
            content = (
                Attachment.search([('url', '=', value['attachment_url'])]).raw
                if value['attachment_url'] else self._get_content_from_url(value['url'])
            ).decode()
            live_url = line.res_url if self._get_custom_attachment(line.res_url) else value['url']
            if content != self._get_content_from_url(live_url).decode():
                self.save_asset(value['url'], value['bundle'], content, value['url'].rpartition('.')[2], draft=True)

    @api.model
    def _publish_draft(self, website_id):
        WebsiteAssets = self.with_context(website_id=website_id)
        draft_attachments = self._get_draft_attachments(website_id)
        for attach in draft_attachments:
            bundle, url = self._split_draft_url(attach.url)
            file_content = WebsiteAssets._get_content_from_url(attach.url).decode()
            WebsiteAssets.save_asset(url, bundle, file_content, url.split('.')[-1])
        self._get_draft_assets(website_id)._apply_active_draft()
        self._delete_draft(website_id)

    @api.model
    def _delete_draft(self, website_id):
        self._get_draft_attachments(website_id).unlink()
        self.env['ir.asset'].with_context(active_test=False).search([
            ('path', 'like', '/_custom_draft/'),
            ('website_id', '=', website_id),
        ]).unlink()

        self._get_draft_assets(website_id).write({'active_draft': -1})
