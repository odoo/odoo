# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models, Command
from odoo.tools.urls import query_update
from werkzeug import urls


class BaseLanguageInstall(models.TransientModel):
    _inherit = "base.language.install"

    website_ids = fields.Many2many('website', string='Websites to translate')

    @api.model
    def default_get(self, fields):
        defaults = super(BaseLanguageInstall, self).default_get(fields)
        website_id = self.env.context.get('params', {}).get('website_id')
        if website_id:
            if 'website_ids' not in defaults:
                defaults['website_ids'] = []
            defaults['website_ids'].append(Command.link(website_id))
        return defaults

    def lang_install(self):
        action = super(BaseLanguageInstall, self).lang_install()
        if self.website_ids and self.lang_ids:
            self.website_ids.language_ids |= self.lang_ids
        params = self.env.context.get('params', {})
        if 'url_return' in params:
            url = params['url_return'].replace('[lang]', self.first_lang_id.url_code)
            return {
                'type': 'ir.actions.client',
                'tag': 'reload',
                'params': {'action_id': 'website_preview?' + urls.url_encode({"path": url})},
            }
        return action

    def lang_install_and_translate(self):
        params = self.env.context['params']
        self.lang_install()
        url = params['url_return'].replace('[lang]', self.first_lang_id.url_code)
        action_params = {
            'path': query_update(url, {'edit_translations': 1}),
            'website_id': params['website_id'],
            'enable_editor': 1,
        }
        return {
            'type': 'ir.actions.client',
            'tag': 'reload',
            'params': {'action_id': 'website.website_preview?' + urls.url_encode(action_params)},
        }
