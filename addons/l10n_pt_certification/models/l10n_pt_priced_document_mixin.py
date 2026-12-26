from collections import defaultdict

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import float_round

from odoo.addons.l10n_pt_certification.const import PT_QR_NOT_SUBJECT_EXEMPTION_REASONS
from odoo.addons.l10n_pt_certification.models.account_tax import (
    L10N_PT_TAX_EXEMPTION_PRINTED_REASONS,
)


class L10nPtPricedDocumentMixin(models.AbstractModel):
    """
    Portuguese documents made of priced lines (``account.move``, ``sale.order``).

    The AT accepts no negative line, so a discount on the whole document is a percentage, folded into each
    line's ``discount`` (``L10nPtPricedLineMixin._l10n_pt_set_discount``).
    """
    _name = 'l10n_pt.priced.document.mixin'
    _description = "Portuguese AT Document (priced lines)"
    _inherit = ['l10n_pt.qr.document.mixin']

    l10n_pt_global_discount = fields.Float(
        string="Global Discount %",
        digits='Discount',
        inverse='_inverse_l10n_pt_global_discount',
    )

    def _l10n_pt_get_lines(self):
        """The priced lines of the documents of ``self``."""
        raise NotImplementedError

    def _l10n_pt_get_product_templates(self):
        # EXTENDS l10n_pt.document.mixin
        return self._l10n_pt_get_lines().product_id.product_tmpl_id

    def _l10n_pt_name_products_in_labels(self):
        # EXTENDS l10n_pt.document.mixin
        self._l10n_pt_get_lines()._l10n_pt_name_product_in_label()

    def _l10n_pt_get_tax_details_by_region(self):
        # EXTENDS l10n_pt.qr.document.mixin
        return self._l10n_pt_split_not_subject_bases(super()._l10n_pt_get_tax_details_by_region())

    @api.onchange('l10n_pt_global_discount')
    def _inverse_l10n_pt_global_discount(self):
        for document in self.filtered(lambda d: d.country_code == 'PT'):
            for line in document._l10n_pt_get_lines():
                line._l10n_pt_set_discount()

    @api.constrains('l10n_pt_global_discount')
    def _check_l10n_pt_global_discount(self):
        # Required by the PT tax authority.
        for document in self.filtered(lambda d: d.country_code == 'PT'):
            if document.l10n_pt_global_discount < 0.0 or document.l10n_pt_global_discount > 100.0:
                raise ValidationError(self.env._("Discount amounts should be between 0% and 100%."))

    def _l10n_pt_get_vat_exemptions_reasons(self):
        """The exemption reasons of the lines, as printed: code and mention."""
        self.ensure_one()
        return sorted({
            L10N_PT_TAX_EXEMPTION_PRINTED_REASONS[reason_code]
            for line in self._l10n_pt_get_lines()
            for reason_code in line._l10n_pt_get_vat_exemption_codes()
        })

    def _l10n_pt_split_not_subject_bases(self, details_by_region):
        """Move the bases not subject to VAT from the exempt category (``E``) to ``L``, apart in the QR code."""
        self.ensure_one()
        for line in self._l10n_pt_get_lines():
            # A line carries one tax, withholding taxes (negative) aside.
            tax = line.tax_ids.filtered(lambda t: t.amount >= 0)[:1]
            if tax.l10n_pt_tax_exemption_reason not in PT_QR_NOT_SUBJECT_EXEMPTION_REASONS:
                continue
            details = details_by_region.get(self._l10n_pt_get_tax_region(tax.tax_group_id), {})
            if 'E' not in details:
                continue
            details['E']['base'] -= line.price_subtotal
            details.setdefault('L', {'base': 0.0, 'vat': 0.0})['base'] += line.price_subtotal
        for details in details_by_region.values():
            if 'E' in details and self.currency_id.is_zero(details['E']['base']):
                del details['E']
        return details_by_region

    def _check_l10n_pt_lines_taxes(self):
        """PT requirement: every priced line carries a tax, which gives its exemption reason when it is exempt."""
        self.filtered(lambda r: r._l10n_pt_country_ok())._l10n_pt_get_lines()._l10n_pt_check_taxes()
        self._check_l10n_pt_lines_exemption_reasons()

    def _check_l10n_pt_lines_exemption_reasons(self):
        """
        A reason must be given whenever tax is not charged (Despacho 8632/2014 3.2.6). The tax itself requires one,
        but a tax stored before that rule may still lack it.
        """
        taxes = self.filtered(lambda r: r._l10n_pt_country_ok())._l10n_pt_get_lines().tax_ids
        if taxes := taxes.filtered(lambda t: t._l10n_pt_lacks_exemption_reason()):
            raise ValidationError(self.env._(
                "A tax that charges nothing needs a VAT exemption reason: set one on %(taxes)s.",
                taxes=taxes.mapped('name'),
            ))


class L10nPtPricedLineMixin(models.AbstractModel):
    """Priced lines of a Portuguese document (``account.move.line``, ``sale.order.line``)."""
    _name = 'l10n_pt.priced.line.mixin'
    _description = "Portuguese AT Document Line (priced)"

    # The default puts the key into the create values, which fires the inverse that applies the document's
    # global discount to a new line.
    l10n_pt_line_discount = fields.Float(
        string="Line Discount",
        digits='Discount',
        default=0.0,
        inverse='_inverse_l10n_pt_line_discount',
    )

    def _l10n_pt_get_document(self):
        """The document the line belongs to."""
        raise NotImplementedError

    def _l10n_pt_is_labelled(self):
        """Whether the line's label must name its product. To override."""
        self.ensure_one()
        return False

    def _l10n_pt_get_label_lang(self):
        """The language the line's default label is written in. To override."""
        self.ensure_one()
        return self.env.lang

    def _l10n_pt_name_product_in_label(self):
        """
        Put the product's name back in front of the labels that lost it: the label is printed, and exported as the
        SAF-T (PT) line Description. Any of its names will do: on Portuguese documents or not, with or without its
        internal reference.
        """
        for line in self.filtered(lambda line: line._l10n_pt_is_labelled()):
            product = line.product_id.with_context(lang=line._l10n_pt_get_label_lang())
            names = [
                product.with_context(l10n_pt_frozen_product_name=pt_name, display_default_code=with_code).display_name
                for pt_name in (True, False)
                for with_code in (True, False)
            ]
            label = line.name or ''
            if not any(label.startswith(name) for name in names):
                line.name = f'{names[0]}\n{label}' if label.strip() else names[0]

    def _l10n_pt_check_taxes(self):
        """The SAF-T (PT) has room for one tax per line, withholding taxes (negative) aside."""
        if self.filtered(lambda line: not line.tax_ids):
            raise ValidationError(self.env._("You cannot create a line without VAT tax."))
        if self.filtered(lambda line: len(line.tax_ids.filtered(lambda t: t.amount >= 0)) > 1):
            raise ValidationError(self.env._(
                "A line can only carry one tax, withholding taxes aside. "
                "Split the line to apply several taxes.",
            ))

    def _l10n_pt_takes_global_discount(self):
        """Whether the document's global discount applies to the line. To override."""
        self.ensure_one()
        return True

    def _l10n_pt_set_discount(self):
        """
        Fold the line and global discounts into ``discount``: 10% and 10% give 19%, 1 - (1 - 0.1) * (1 - 0.1).

        Rounding to twice the Discount decimals plus two only drops float noise (18.999999999999993 for 19).
        """
        self.ensure_one()
        global_discount = 0.0
        if self._l10n_pt_takes_global_discount():
            global_discount = self._l10n_pt_get_document().l10n_pt_global_discount
        line_discount = self.l10n_pt_line_discount or 0.0
        precision = 2 * self.env['decimal.precision'].precision_get('Discount') + 2
        self.discount = float_round(100 - (100 - global_discount) * (100 - line_discount) / 100, precision_digits=precision)

    def _l10n_pt_keep_given_discounts(self, vals_list):
        """
        Make the ``discount`` given to lines created without ``l10n_pt_line_discount`` (PoS, imports, API) their line
        discount: otherwise the default one (0) fires the inverse, which drops it.

        :param vals_list: the values the lines were created with, in the order of ``self``
        """
        lines_by_discount = defaultdict(self.browse)
        for line, vals in zip(self, vals_list):
            if (
                vals.get('discount')
                and 'l10n_pt_line_discount' not in vals
                and line._l10n_pt_get_document().country_code == 'PT'
            ):
                lines_by_discount[vals['discount']] |= line
        for discount, lines in lines_by_discount.items():
            lines.l10n_pt_line_discount = discount

    @api.onchange('l10n_pt_line_discount')
    def _inverse_l10n_pt_line_discount(self):
        for line in self.filtered(lambda line: line._l10n_pt_get_document().country_code == 'PT'):
            line._l10n_pt_set_discount()

    @api.constrains('l10n_pt_line_discount')
    def _check_l10n_pt_line_discount(self):
        for line in self:
            if line.l10n_pt_line_discount < 0.0 or line.l10n_pt_line_discount > 100.0:
                raise ValidationError(self.env._("Discount amounts should be between 0% and 100%."))

    def _l10n_pt_get_vat_exemption_codes(self):
        """The codes of the VAT exemption reasons of the line's taxes, e.g. ``['M16', 'M19']``."""
        self.ensure_one()
        return sorted(set(self.tax_ids.filtered('l10n_pt_tax_exemption_reason').mapped('l10n_pt_tax_exemption_reason')))

    def _l10n_pt_get_line_vat_exemptions_reasons(self):
        """PT requirement: the exemption codes on the line, e.g. ``[M16], [M19]``, linking it to the printed reasons."""
        return ", ".join(f"[{code}]" for code in self._l10n_pt_get_vat_exemption_codes())
