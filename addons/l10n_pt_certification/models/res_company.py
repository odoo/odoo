from stdnum.pt import nif

from odoo import api, fields, models
from odoo.exceptions import AccessError, RedirectWarning, UserError

from odoo.addons.l10n_pt_certification.models.l10n_pt_document_mixin import (
    l10n_pt_shared_series_access_error,
)
from odoo.addons.l10n_pt_certification.utils import hashing as pt_hash_utils


class ResCompany(models.Model):
    _inherit = "res.company"

    l10n_pt_region_code = fields.Char('Region Code', compute='_compute_l10n_pt_region_code', store=True, readonly=False)

    @api.depends('country_id', 'state_id')
    def _compute_l10n_pt_region_code(self):
        for company in self.filtered(lambda c: c.country_id.code == 'PT'):
            if company.state_id == self.env.ref('base.state_pt_pt-20'):
                company.l10n_pt_region_code = 'PT-AC'
            elif company.state_id == self.env.ref('base.state_pt_pt-30'):
                company.l10n_pt_region_code = 'PT-MA'
            else:
                company.l10n_pt_region_code = 'PT'

    @api.onchange('country_id')
    def _onchange_country_id_l10n_pt(self):
        """The AT's rounding requirements call for round_globally."""
        for company in self.filtered(lambda c: c.country_id.code == "PT"):
            company.tax_calculation_rounding_method = 'round_globally'

    def _l10n_pt_has_valid_vat(self):
        self.ensure_one()
        return bool(self.vat) and nif.is_valid(self.vat)

    def _l10n_pt_check_company_vat(self):
        """A document prints, signs and exports the NIF of its company: it cannot be issued without a valid one."""
        if self.filtered(lambda company: not company._l10n_pt_has_valid_vat()):
            raise RedirectWarning(
                self.env._("Please define the VAT on your company (e.g. PT123456789)"),
                self.env.ref('base.action_res_company_form').id,
                self.env._("Company Settings"),
            )

    def _l10n_pt_get_legal_tz(self):
        """The time zone of the company's region, in which documents print their times."""
        self.ensure_one()
        return {'PT-AC': 'Atlantic/Azores', 'PT-MA': 'Atlantic/Madeira'}.get(self.l10n_pt_region_code, 'Europe/Lisbon')

    def _get_hash_versioning_list(self):
        # The signing service's public keys by version: `_verify_hashed_move` picks the one stored in each hash.
        if self.account_fiscal_country_id.code != 'PT':
            return super()._get_hash_versioning_list()
        return pt_hash_utils.get_public_keys(self.env)

    def _check_hash_integrity(self):
        # EXTENDS account
        try:
            return super()._check_hash_integrity()
        except AccessError as e:
            if self.account_fiscal_country_id.code == 'PT' and (shared_series_error := l10n_pt_shared_series_access_error(self.env, e)):
                raise shared_series_error from e
            raise

    def _l10n_pt_check_documents_hash_integrity(self, model_name):
        """The integrity report of the company's signed documents of ``model_name``."""
        self.ensure_one()
        if self.account_fiscal_country_id.code != 'PT':
            raise UserError(self.env._('This feature is only available for Portuguese companies.'))
        return self.env[model_name]._l10n_pt_check_hash_integrity(self)

    def _verify_hashed_move(self, move, previous_hash, versioning_list, current_versioning_index):
        if self.account_fiscal_country_id.code != 'PT':
            return super()._verify_hashed_move(move, previous_hash, versioning_list, current_versioning_index)
        if not move._l10n_pt_is_signed_for_at():
            # Hashed by core: verified against core's hash versions, not the AT signing keys.
            return super()._verify_hashed_move(move, previous_hash, super()._get_hash_versioning_list(), current_versioning_index)
        __, previous_hash = pt_hash_utils.split_inalterable_hash(previous_hash)
        message = pt_hash_utils.get_message_to_hash(move._l10n_pt_get_hash_values(), previous_hash)
        public_key = pt_hash_utils.get_public_key(versioning_list, move.inalterable_hash)
        is_valid = bool(public_key) and pt_hash_utils.verify_integrity(message, move.inalterable_hash, public_key)
        return is_valid, current_versioning_index
