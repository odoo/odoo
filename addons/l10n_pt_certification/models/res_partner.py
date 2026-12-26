import re

from odoo import api, models
from odoo.exceptions import UserError

from odoo.addons.l10n_pt_certification.const import L10N_PT_GENERIC_NIF


def _l10n_pt_normalize_vat(vat):
    return re.sub(r'[^0-9A-Z]', '', (vat or '').upper())


def _l10n_pt_is_nif(vat):
    """Whether ``vat`` is neither empty nor the generic NIF of a final consumer."""
    return bool(vat) and re.sub(r'[^0-9]', '', vat) != L10N_PT_GENERIC_NIF


class ResPartner(models.Model):
    _inherit = 'res.partner'

    def _l10n_pt_get_vat(self):
        """
        The tax number as the QR code and the SAF-T expect it: without the country prefix (QR spec v1.1 §4 field B,
        Portaria 302/2016 2.2.4), but with its letters (NL000099998B57 gives 000099998B57).
        """
        self.ensure_one()
        vat = _l10n_pt_normalize_vat(self.vat)
        return vat[2:] if re.match(r'^[A-Z]{2}', vat) else vat

    def _l10n_pt_has_nif(self):
        """Whether the partner has a tax number of its own; False for an empty recordset."""
        return _l10n_pt_is_nif(self.vat)

    @api.model
    def _l10n_pt_final_consumer(self):
        """The generic customer 'Consumidor final' (NIF 999999990), or an empty recordset when it was deleted."""
        return self.env.ref('l10n_pt_certification.pt_final_consumer', raise_if_not_found=False) or self.browse()

    def _l10n_pt_partners_with_issued_documents(self):
        """The partners of ``self``'s commercial entities to which a PT document was issued."""
        partner_ids = set()
        for model_name in self.env['l10n_pt.at.series']._l10n_pt_document_models():
            # sudo: documents of every company count, whichever ones the user may see.
            for [partner] in self.env[model_name].sudo()._read_group(
                [
                    ('partner_id.commercial_partner_id', 'in', self.commercial_partner_id.ids),
                    ('l10n_pt_document_number', '!=', False),
                ],
                groupby=['partner_id'],
            ):
                partner_ids.add(partner.id)
        return self.browse(partner_ids)

    def write(self, vals):
        if 'vat' in vals or 'name' in vals:
            self._l10n_pt_check_identity_change(vals)
        return super().write(vals)

    def _l10n_pt_check_identity_change(self, vals):
        """
        Once documents were issued to a customer, only an empty or generic NIF can be filled in (Despacho 8632/2014
        3.3.3), and without a NIF its name cannot change (3.3.4).
        """
        new_vat = _l10n_pt_normalize_vat(vals.get('vat'))
        vat_changes = name_changes = self.browse()
        if 'vat' in vals:
            vat_changes = self.filtered(lambda p: p._l10n_pt_has_nif() and _l10n_pt_normalize_vat(p.vat) != new_vat)
        if 'name' in vals and not _l10n_pt_is_nif(new_vat):
            name_changes = self.filtered(lambda p: p.name and p.name != vals['name'] and not p._l10n_pt_has_nif())
        if not vat_changes and not name_changes:
            return
        issued_to = (vat_changes | name_changes)._l10n_pt_partners_with_issued_documents()
        if vat_changes.filtered(lambda p: p.commercial_partner_id in issued_to.commercial_partner_id):
            raise UserError(self.env._("You cannot change the VAT number of a partner that already has issued documents."))
        # The name printed on a document is that of its partner, or of the commercial entity above it.
        if name_changes.filtered(lambda p: p in issued_to or (p == p.commercial_partner_id and p in issued_to.commercial_partner_id)):
            raise UserError(self.env._("You cannot change the name of a partner without a VAT number that already has issued documents."))
