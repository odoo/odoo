# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json

from odoo import api, models


THEME_MANIFEST_KEYS = (
    'configurator_snippets',
    'configurator_snippets_addons',
    'description',
    'images',
    'theme_customizations',
)


class IrModuleModule(models.Model):
    _inherit = 'ir.module.module'

    @api.model
    def _get_manifest(self, module_name):
        return super()._get_manifest(module_name) or self._get_imported_module_manifest(module_name)

    @api.model
    def _get_imported_module_manifest(self, module_name):
        attachment = self.env['ir.attachment'].sudo().search([
            ('url', '=', f'/{module_name}/__manifest__.json'),
            ('res_model', '=', 'ir.module.module'),
            ('type', '=', 'binary'),
        ], limit=1)
        if not attachment.raw:
            return {}
        try:
            return json.loads(attachment.raw.content)
        except ValueError:
            return {}

    def _pre_import_module(self, mod, terp):
        super()._pre_import_module(mod, terp)
        if terp.get('category', '').split('/')[0] != 'Theme' and not mod.name.startswith('theme_'):
            return
        manifest_url = f'/{mod.name}/__manifest__.json'
        manifest = {key: terp[key] for key in THEME_MANIFEST_KEYS if key in terp}
        attachment_vals = {
            'name': manifest_url,
            'url': manifest_url,
            'res_model': 'ir.module.module',
            'res_id': mod.id,
            'type': 'binary',
            'raw': json.dumps(manifest, default=list).encode(),
            'mimetype': 'application/json',
        }
        IrAttachment = self.env['ir.attachment'].sudo()
        if attachment := IrAttachment.search([
            ('url', '=', manifest_url),
            ('res_model', '=', 'ir.module.module'),
            ('type', '=', 'binary'),
        ], limit=1):
            attachment.write(attachment_vals)
        else:
            attachment = IrAttachment.create(attachment_vals)
            self.env['ir.model.data'].create({
                'name': f'attachment_manifest_{mod.name}',
                'model': 'ir.attachment',
                'module': mod.name,
                'res_id': attachment.id,
            })

    def _post_import_module(self, mod):
        super()._post_import_module(mod)
        theme = self.search([
            ('id', '=', mod.id),
            ('category_id', 'child_of', self.env.ref('base.module_category_theme').id),
        ])
        if theme:
            self.update_theme_images()
            for website in theme._theme_get_upgrade_website_ids():
                theme._theme_load(website)

    def _theme_upgrade_themes(self):
        imported_themes = self.filtered('imported')
        super(IrModuleModule, self - imported_themes)._theme_upgrade_themes()
        for theme in imported_themes:
            for website in theme._theme_get_upgrade_website_ids():
                theme._theme_load(website)
