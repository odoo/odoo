from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain
from odoo.tools import groupby


class BarcodeUniquenessMixin(models.AbstractModel):
    _name = 'barcode.uniqueness.mixin'
    _description = "Barcode Uniqueness Mixin"
    _explanation = "Provides a reusable mechanism to ensure barcodes remain unique across different inventory objects, prevents assigning the same barcode to conflicting records."

    barcode = fields.Char("Barcode", copy=False)

    @api.constrains('barcode')
    def _check_barcode_cross_model_uniqueness(self):
        for company_id, barcodes_within_company in self._group_barcodes_by_company():
            if barcodes_within_company:
                self._check_duplicated_barcodes(barcodes_within_company, company_id)

    def _check_duplicated_barcodes(self, barcodes_within_company, company_id):
        _ = self.env._
        error_message_by_model = {
            'stock.location': _("The barcode is already assigned to a location."),
            'product.product': _("The barcode is already assigned to a product."),
            'product.uom': _("The barcode is already assigned to a packaging."),
            'stock.package.type': _("The barcode is already assigned to a package type."),
            'stock.picking.type': _("The barcode is already assigned to an operation type."),
        }
        for model_name, error_message in error_message_by_model.items():
            # Skip own model and product <-> packaging, whose uniqueness is already ensured by the `product` module
            if model_name == self._name or {model_name, self._name} == {'product.product', 'product.uom'}:
                continue
            domain = Domain('barcode', 'in', barcodes_within_company)
            # Packagings and package types can be scanned in any company, so their barcodes are unique globally
            if company_id and model_name not in ('product.uom', 'stock.package.type'):
                domain = Domain.AND([domain, Domain('company_id', 'in', (False, company_id))])
            if self.env[model_name].search_count(domain, limit=1):
                raise ValidationError(error_message)

    def _group_barcodes_by_company(self):
        return [
            (company_id, [r.barcode for r in records if r.barcode])
            for company_id, records in groupby(self, lambda r: r.company_id.id)
        ]
