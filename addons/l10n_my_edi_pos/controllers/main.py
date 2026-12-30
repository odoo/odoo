from odoo.addons.point_of_sale.controllers.main import PosController


class L10nMyPosController(PosController):

    def _get_missing_billing_fields(self, pos_order, partner):
        # EXTENDS point_of_sale
        missing_fields = super()._get_missing_billing_fields(pos_order, partner)
        if pos_order.company_id._l10n_my_edi_enabled():
            for fname in ('l10n_my_identification_type', 'l10n_my_identification_number'):
                if not partner[fname]:
                    missing_fields.add(fname)
            if not partner._l10n_my_edi_get_tin_for_myinvois():
                is_malaysian = partner.country_id.code == 'MY'
                missing_fields.add('vat' if is_malaysian else 'l10n_my_edi_malaysian_tin')
        return missing_fields
