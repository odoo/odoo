# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.exceptions import AccessError


class WebsitePagePropertiesBase(models.TransientModel):
    _name = 'website.page.properties.base'
    _description = "Page Properties Base"

    target_model_id = fields.Reference(selection='_selection_target_model_id', required=True)
    website_id = fields.Many2one('website', required=True)
    menu_ids = fields.One2many('website.menu', compute='_compute_menu_ids')
    is_in_menu = fields.Boolean(compute='_compute_is_in_menu', inverse='_inverse_is_in_menu')
    url = fields.Char(required=True)
    is_homepage = fields.Boolean(compute='_compute_is_homepage', inverse='_inverse_is_homepage', string='Homepage')
    can_publish = fields.Boolean(compute='_compute_can_publish')
    is_published = fields.Boolean(compute='_compute_is_published', inverse='_inverse_is_published')
    published_date = fields.Datetime(compute='_compute_published_date', inverse='_inverse_published_date', readonly=False)
    publish_on = fields.Datetime(compute='_compute_publish_on', inverse='_inverse_publish_on', readonly=False)
    can_edit_seo_name = fields.Boolean(compute='_compute_can_edit_seo_name')
    # The `seo_name` is translated like the one of the target.
    seo_name = fields.Char(
        compute='_compute_seo_name', inverse='_inverse_seo_name', readonly=False, translate=True,
        help="This value will be escaped to be compliant with all major browsers and used in url. "
             "Keep it empty to use the default name of the record.")

    def action_unschedule(self):
        for record in self:
            target = record.target_model_id
            if target and 'publish_on' in target._fields:
                target.publish_on = False

    def _selection_target_model_id(self):
        return [(model.model, model.name) for model in self.env['ir.model'].sudo().search([])]

    def _get_menu_domain(self, url=None):
        self.ensure_one()
        target = self.target_model_id
        domain = [
            ('website_id', '=', self.website_id.id),
            ('id', 'child_of', self.website_id.menu_id.id),
        ]
        url_to_check = url or self.url
        # For website pages, rely primarily on page_id as it stays stable
        # across URL changes. Fall back to URL for non-page targets.
        if target and target._name == 'website.page' and target.id:
            domain += ['|', ('page_id', '=', target.id), ('url', '=', url_to_check)]
        else:
            domain += [('url', '=', url_to_check)]
        return domain

    @api.depends('target_model_id')
    def _compute_published_date(self):
        for record in self:
            target = record.target_model_id
            if target and 'published_date' in target._fields:
                record.published_date = target.published_date
            else:
                record.published_date = False

    def _inverse_published_date(self):
        for record in self:
            target = record.target_model_id
            if target and 'published_date' in target._fields:
                target.published_date = record.published_date

    @api.depends('target_model_id')
    def _compute_publish_on(self):
        for record in self:
            target = record.target_model_id
            if target and 'publish_on' in target._fields:
                record.publish_on = target.publish_on
            else:
                record.publish_on = False

    def _inverse_publish_on(self):
        for record in self:
            target = record.target_model_id
            if target and 'publish_on' in target._fields:
                target.publish_on = record.publish_on
                if record.publish_on:
                    target.is_published = False

    def _get_seo_target(self):
        """ Return the target record, or False if it has no `seo_name`.
        Pages have a fully customizable URL instead. """
        self.ensure_one()
        target = self.target_model_id
        if not target or target._name in ('website.page', 'ir.ui.view') or 'seo_name' not in target._fields:
            return False
        return target

    @api.depends('target_model_id', 'website_id')
    def _compute_can_edit_seo_name(self):
        for record in self:
            target = record._get_seo_target()
            record.can_edit_seo_name = bool(target) and record._can_write_seo_name(target)

    def _can_write_seo_name(self, target):
        """ Return whether the current user can edit the `seo_name` of the
        target. """
        try:
            self.website_id._check_user_can_modify(target)
        except AccessError:
            return False
        return target.has_field_access(target._fields['seo_name'], 'write')

    @api.depends('can_edit_seo_name')
    def _compute_seo_name(self):
        for record in self:
            record.seo_name = record.can_edit_seo_name and record._get_seo_target().seo_name

    def _inverse_seo_name(self):
        slugify = self.env['ir.http']._slugify
        for record in self.filtered('can_edit_seo_name'):
            # An empty string only empties the translation of the current language.
            # False would remove all of them.
            record._get_seo_target().seo_name = slugify(record.seo_name or '')

    def _update_field_translations(self, field_name, translations, digest=None, source_lang=''):
        if field_name != 'seo_name':
            return super()._update_field_translations(field_name, translations, digest, source_lang)

        # The translations of the custom URL are the ones of the target, where
        # they are stored
        self.ensure_one()
        if not self.can_edit_seo_name:
            return False
        slugify = self.env['ir.http']._slugify
        return self._get_seo_target()._update_field_translations('seo_name', {
            lang: value and slugify(value)
            for lang, value in translations.items()
        }, digest, source_lang)

    @api.depends('url', 'website_id')
    def _compute_menu_ids(self):
        for record in self:
            record.menu_ids = self.env['website.menu'].search(record._get_menu_domain())

    @api.depends('menu_ids')
    def _compute_is_in_menu(self):
        for record in self:
            record.is_in_menu = bool(record.menu_ids)

    def _inverse_is_in_menu(self):
        self.ensure_one()
        target = self.target_model_id
        if self.is_in_menu:
            if not self.menu_ids:
                self.env['website.menu'].create({
                    'name': target.name,
                    'url': self.url,
                    'parent_id': self.website_id.menu_id.id,
                    'website_id': self.website_id.id,
                    'page_id': target.id if (target and target._name == 'website.page') else False,
                })
        else:
            # If the page is no longer in menu, remove any relevant menu even
            # if `menu_ids` is empty due to URL changes in the same save.
            menus = self.menu_ids or self.env['website.menu'].search(self._get_menu_domain())
            if menus:
                menus.unlink()

    @api.depends('url', 'website_id.homepage_url')
    def _compute_is_homepage(self):
        for record in self:
            url = record.url
            current_homepage_url = record.website_id.homepage_url or '/'
            # If the url field matches the website's homepage_url, we know this
            # is the homepage.
            # However, the url field contains the url of the accessed route.
            # Therefore, being on '/' means we went through the homepage
            # controller and the request was rerouted.
            record.is_homepage = url == current_homepage_url or url == '/'

    def _inverse_is_homepage(self):
        self.ensure_one()
        url = self.url
        self._update_homepage(url)

    def _update_homepage(self, url):
        if self.is_homepage:
            if url and url != '/':
                self.website_id.homepage_url = url
        else:
            self.website_id.homepage_url = False

    @api.depends('target_model_id')
    def _compute_can_publish(self):
        for record in self:
            target = record.target_model_id
            if target._name == 'ir.ui.view':
                # Check we are in a non-custom state to avoid messing with
                # manually set values.
                record.can_publish = self._is_ir_ui_view_published(target) or self._is_ir_ui_view_unpublished(target)

                # FIXME disabled for the moment because it does not hide the url
                # in the sitemap and it is difficult to find a fix that would be
                # consistent. To revisit later.
                record.can_publish = False
            elif 'can_publish' in target._fields:
                record.can_publish = target.can_publish
            else:
                record.can_publish = False

    @api.depends('target_model_id')
    def _compute_is_published(self):
        for record in self:
            target = record.target_model_id
            if target._name == 'ir.ui.view':
                record.is_published = self._is_ir_ui_view_published(target)
            elif 'is_published' in target._fields:
                record.is_published = target.is_published
            else:
                record.is_published = False

    def _inverse_is_published(self):
        self.ensure_one()
        target = self.target_model_id
        if target._name == 'ir.ui.view':
            if self.can_publish:
                if self.is_published:
                    # Publish
                    target.visibility = 'public'
                    target.group_ids -= self._get_ir_ui_view_unpublish_group()
                else:
                    # Unpublish
                    target.visibility = 'restricted_group'
                    target.group_ids += self._get_ir_ui_view_unpublish_group()
        elif 'is_published' in target._fields:
            target.is_published = self.is_published

    def _get_ir_ui_view_unpublish_group(self):
        return self.env.ref('base.group_user')

    def _is_ir_ui_view_unpublished(self, view):
        view.ensure_one()
        return (view.visibility == 'restricted_group' and
                self._get_ir_ui_view_unpublish_group() in view.group_ids.all_implied_ids)

    def _is_ir_ui_view_published(self, view):
        view.ensure_one()
        return not view.visibility


class WebsitePageProperties(models.TransientModel):
    _name = 'website.page.properties'
    _description = "Page Property"
    _inherit = [
        'website.page.properties.base',
    ]

    target_model_id = fields.Many2one('website.page')
    name = fields.Char(related='target_model_id.name', readonly=False, copy=True)
    url = fields.Char(related='target_model_id.url', readonly=False)
    website_indexed = fields.Boolean(related='target_model_id.website_indexed', readonly=False)
    visibility = fields.Selection(related='target_model_id.visibility', readonly=False)
    visibility_password_display = fields.Char(related='target_model_id.visibility_password_display', readonly=False)
    group_ids = fields.Many2many(related='target_model_id.group_ids', readonly=False)
    is_new_page_template = fields.Boolean(related='target_model_id.is_new_page_template', readonly=False)

    has_parent_page = fields.Boolean(compute='_compute_has_parent_page', readonly=False,
        help="Improve navigation and hierarchy of site by adding parent page in breadcrumbs format.")
    parent_id = fields.Many2one(related='target_model_id.parent_id', readonly=False,
        ui_domain="['|', ('website_id', '=?', website_id), ('website_id', '=', False), ('id', '!=', target_model_id)]")
    old_url = fields.Char()
    redirect_old_url = fields.Boolean(default=False, store=False)
    redirect_type = fields.Selection(
        [
            ('301', '301 Moved permanently'),
            ('302', '302 Moved temporarily'),
        ],
        default='301',
        store=False,
        required=True,
    )
    url_in_website_default_lang = fields.Char(compute='_compute_url_in_website_default_lang')

    @api.depends('url')
    def _compute_url_in_website_default_lang(self):
        for page_properties in self:
            website_default_lang = page_properties.website_id.default_lang_id.code
            page_properties.url_in_website_default_lang = page_properties.with_context(lang=website_default_lang).url

    @api.depends('url', 'website_id.homepage_url')
    def _compute_is_homepage(self):
        """
        Don't match is_homepage when url is '/' as this model's url is not the
        accessed route's url.
        """
        for record in self:
            current_homepage_url = record.website_id.homepage_url or '/'
            record.is_homepage = record.url_in_website_default_lang == current_homepage_url

    def _inverse_is_homepage(self):
        self.ensure_one()
        website_default_lang = self.website_id.default_lang_id.code
        url = self.with_context(lang=website_default_lang).url
        self._update_homepage(url)

    @api.depends('parent_id')
    def _compute_has_parent_page(self):
        for page in self:
            page.has_parent_page = bool(page.parent_id)

    @api.onchange('has_parent_page')
    def _onchange_has_parent_page(self):
        domain = self.website_id.website_domain() + [('url', '=', self.website_id.homepage_url or '/')]
        homepage = self.env['website.page'].search(domain, limit=1)
        self.parent_id = (self.has_parent_page and (self.parent_id or homepage)) or False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('is_homepage'):
                vals['parent_id'] = False
        records = super().create(vals_list)
        for record in records:
            record.old_url = record.url_in_website_default_lang
        return records

    def write(self, vals):
        # If the page is being set as homepage, clear its parent page
        if 'is_homepage' in vals:
            vals['parent_id'] = False
        write_result = super().write(vals)

        # Once website.page has been written, the url might have been modified.
        # We can now create the redirects.
        for record in self:
            old_url = record.old_url
            new_url = record.url_in_website_default_lang
            if old_url != new_url:
                if record.redirect_old_url:
                    self.env['website.rewrite'].create(
                        {
                            'name': record.with_context(lang='en_US').name,
                            'redirect_type': record.redirect_type,
                            'url_from': old_url,
                            'url_to': new_url,
                            'website_id': record.website_id.id,
                        }
                    )
                record.old_url = new_url

        return write_result
