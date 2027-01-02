from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.tools import SQL


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    # The name frozen at first issue: a product's description cannot change afterwards (Despacho 8632/2014 3.3.5).
    # A copy, so that companies outside Portugal can still rename the product.
    l10n_pt_product_name = fields.Char(
        string="Name on Portuguese documents",
        readonly=True,
        copy=False,
        help="The name of the product when it was first used on a Portuguese document. Portuguese "
             "companies, their documents and the SAF-T (PT) keep using it, and Portuguese companies cannot "
             "rename the product.",
    )
    l10n_pt_name_locked = fields.Boolean(
        string="Name locked for Portugal",
        compute='_compute_l10n_pt_name_locked',
        help="The active company is Portuguese and the product was used on Portuguese documents: its name cannot change.",
    )

    @api.depends('l10n_pt_product_name')
    @api.depends_context('company')
    def _compute_l10n_pt_name_locked(self):
        is_pt_company = self.env.company.account_fiscal_country_id.code == 'PT'
        for template in self:
            template.l10n_pt_name_locked = is_pt_company and bool(template.l10n_pt_product_name)

    @api.model
    def _l10n_pt_shows_pt_name(self):
        """
        Whether to show products under their name on Portuguese documents: in a Portuguese company, unless the context
        key `l10n_pt_frozen_product_name` decides, for documents and PoS sessions of a company that is not active.
        """
        shows_pt_name = self.env.context.get('l10n_pt_frozen_product_name')
        if shows_pt_name is None:
            return self.env.company.account_fiscal_country_id.code == 'PT'
        return bool(shows_pt_name)

    @api.model
    def _l10n_pt_format_display_name(self, name, code):
        """Format a name like core's display names, with its internal reference when shown."""
        if self.env.context.get('display_default_code', True) and code:
            if self.env.context.get('formatted_display_name'):
                return f'{name}\t--{code}--'
            return f'[{code}] {name}'
        return name

    @api.model
    def _l10n_pt_read_pt_names(self, products, values_list):
        """Replace ``name`` in ``values_list``, from ``products.read()``, with the name on Portuguese documents."""
        read_products = products.browse([values['id'] for values in values_list])
        pt_names = {product.id: product.l10n_pt_product_name for product in read_products}
        for values in values_list:
            if pt_name := pt_names[values['id']]:
                values['name'] = pt_name

    @api.model
    def _l10n_pt_search_pt_name(self, domain, operator, value):
        pt_domain = Domain('l10n_pt_product_name', operator, value)
        if operator in Domain.NEGATIVE_OPERATORS:
            return Domain(domain) & pt_domain
        return Domain(domain) | pt_domain

    @api.depends('l10n_pt_product_name')
    @api.depends_context('company', 'l10n_pt_frozen_product_name')
    def _compute_display_name(self):
        # EXTENDS product
        super()._compute_display_name()
        if self._l10n_pt_shows_pt_name():
            for template in self.filtered('l10n_pt_product_name'):
                template.display_name = self._l10n_pt_format_display_name(
                    template.l10n_pt_product_name, template.default_code,
                )

    @api.model
    def _search_display_name(self, operator, value):
        # EXTENDS product
        domain = super()._search_display_name(operator, value)
        if self._l10n_pt_shows_pt_name():
            return self._l10n_pt_search_pt_name(domain, operator, value)
        return domain

    def read(self, fields=None, load='_classic_read'):
        # EXTENDS base
        # Every view and the PoS read `name` through `read()`.
        values_list = super().read(fields, load)
        if (not fields or 'name' in fields) and self._l10n_pt_shows_pt_name():
            self._l10n_pt_read_pt_names(self, values_list)
        return values_list

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._l10n_pt_check_name_length(vals.get('name'))
        # Core copies the reference given in `vals` to the variant after creating it, and only if it has none:
        # the missing ones are generated once that is done.
        templates = super(ProductTemplate, self.with_context(l10n_pt_template_create=True)).create(vals_list).with_env(self.env)
        templates.product_variant_ids._l10n_pt_set_missing_reference()
        return templates

    def write(self, vals):
        if 'l10n_pt_product_name' in vals:
            raise UserError(self.env._("The name on Portuguese documents cannot be set by hand."))
        if 'name' in vals:
            self._l10n_pt_check_name_length(vals['name'])
            self.filtered(lambda template: template.name != vals['name'])._l10n_pt_check_rename()
        return super().write(vals)

    def _update_field_translations(self, field_name, translations, digest=None, source_lang=''):
        # EXTENDS base
        # The translation dialog saves without `write()`.
        if field_name == 'name':
            self.filtered(lambda template: any(
                template.with_context(lang=lang).name != value for lang, value in translations.items()
            ))._l10n_pt_check_rename()
        return super()._update_field_translations(field_name, translations, digest=digest, source_lang=source_lang)

    @api.model
    def _l10n_pt_check_name_length(self, name):
        """The SAF-T (PT) requires at least 2 characters (SAFPTProductDescription)."""
        if len(name or '') < 2:
            raise UserError(self.env._("Product names have to be at least 2 characters long."))

    def _l10n_pt_check_rename(self):
        """A product used on Portuguese documents keeps its name (Despacho 8632/2014 3.3.5)."""
        if used := self.filtered('l10n_pt_name_locked'):
            raise UserError(self.env._(
                "You cannot modify the name of a product that has been used on Portuguese documents: %(products)s.",
                products=used.mapped('display_name'),
            ))

    def _l10n_pt_freeze_name(self, langs=()):
        """
        Set the missing names on Portuguese documents: the name in Portuguese, else in the first of ``langs`` it is
        stored in, else in English.
        """
        if not (templates := self.filtered(lambda template: not template.l10n_pt_product_name)):
            return
        templates.flush_recordset(['name'])
        # Only the stored translations count: the ORM would read a missing one as the English name.
        stored_names = SQL(", ").join(
            SQL("NULLIF(name->>%s, '')", lang) for lang in dict.fromkeys(['pt_PT', *filter(None, langs), 'en_US'])
        )
        self.env.cr.execute(SQL(
            "UPDATE product_template SET l10n_pt_product_name = COALESCE(%s) WHERE id = ANY(%s) AND l10n_pt_product_name IS NULL",
            stored_names, templates.ids,
        ))
        templates.invalidate_recordset(['l10n_pt_product_name'])
        templates.modified(['l10n_pt_product_name'])
