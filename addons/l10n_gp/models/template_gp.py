from odoo import models
from odoo.addons.account.models.chart_template import template

DOMESTIC = 'fiscal_position_template_gp'
FR_B2B = 'fiscal_position_template_fr_mc_b2b'
FR = 'fiscal_position_template_domestic'
MQ = 'fiscal_position_template_mq'
RE = 'fiscal_position_template_re'
GF_B2B = 'fiscal_position_template_gf_b2b'
GF = 'fiscal_position_template_gf'
YT_B2B = 'fiscal_position_template_yt_b2b'
YT = 'fiscal_position_template_yt'
IMPORT_EXPORT = 'fiscal_position_template_import_export'

GP_ACTIVES_TAXES = {
    'tva_acq_specifique': {'fiscal_position_ids': f'{DOMESTIC},{MQ}'},
    'tva_acq_super_reduite': {'fiscal_position_ids': f'{DOMESTIC},{MQ}'},
    'tva_imm_specifique': {'fiscal_position_ids': f'{DOMESTIC},{MQ}'},
    'tva_imm_super_reduite': {'fiscal_position_ids': f'{DOMESTIC},{MQ}'},
    'tva_import_outside_eu_8_5': {
        'fiscal_position_ids': f'{FR_B2B},{FR},{RE},{GF_B2B},{GF},{YT_B2B},{YT},{IMPORT_EXPORT}',
        'original_tax_ids': 'tva_acq_specifique',
    },
    'tva_import_outside_eu_2_1': {
        'fiscal_position_ids': f'{FR_B2B},{FR},{RE},{GF_B2B},{GF},{YT_B2B},{YT},{IMPORT_EXPORT}',
        'original_tax_ids': 'tva_acq_super_reduite',
    },
    'tva_acq_encaissement_specifique': {'fiscal_position_ids': f'{DOMESTIC},{MQ},{FR_B2B},{FR},{RE}'},
    'tva_acq_encaissement_super_reduite': {'fiscal_position_ids': f'{DOMESTIC},{MQ},{FR_B2B},{FR},{RE}'},
    'tva_purchase_service_8_5_import': {
        'fiscal_position_ids': f'{GF_B2B},{GF},{YT_B2B},{YT},{IMPORT_EXPORT}',
        'original_tax_ids': 'tva_acq_encaissement_specifique',
    },
    'tva_purchase_service_2_1_import': {
        'fiscal_position_ids': f'{GF_B2B},{GF},{YT_B2B},{YT},{IMPORT_EXPORT}',
        'original_tax_ids': 'tva_acq_encaissement_super_reduite',
    },
    'tva_specifique': {'fiscal_position_ids': f'{DOMESTIC},{MQ}'},
    'tva_super_reduite': {'fiscal_position_ids': f'{DOMESTIC},{MQ}'},
    'tva_sale_good_0': {'fiscal_position_ids': f'{DOMESTIC},{MQ}'},
    'tva_sale_good_export_0': {
        'fiscal_position_ids': f'{FR_B2B},{FR},{RE},{GF_B2B},{GF},{YT_B2B},{YT},{IMPORT_EXPORT}',
        'original_tax_ids': 'tva_super_reduite,tva_intermediaire,tva_reduite,tva_specifique,tva_normale,tva_sale_good_0',
    },
    'tva_normale_encaissement': {
        'fiscal_position_ids': FR_B2B,
        'original_tax_ids': 'tva_specifique_encaissement',
    },
    'tva_specifique_encaissement': {'fiscal_position_ids': f'{DOMESTIC},{MQ},{FR},{RE},{GF},{YT}'},
    'tva_super_reduite_encaissement': {'fiscal_position_ids': f'{DOMESTIC},{MQ},{FR_B2B},{FR},{RE},{GF},{YT}'},
    'tva_sale_service_0': {'fiscal_position_ids': f'{DOMESTIC},{MQ},{FR_B2B},{FR},{RE},{GF},{YT}'},
    'tva_sale_service_export_0': {
        'fiscal_position_ids': f'{GF_B2B},{YT_B2B},{IMPORT_EXPORT}',
        'original_tax_ids': 'tva_specifique_encaissement,tva_super_reduite_encaissement,tva_sale_service_0',
    },
}


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('gp')
    def _get_gp_template_data(self):
        return {
            'name': self.env._('Companies Accounting Plan'),
            'code_digits': '6',
            'parent': 'fr_comp',
        }

    @template('gp_asso')
    def _get_gp_asso_template_data(self):
        return {
            'name': self.env._('Association Accounting Plan'),
            'code_digits': '6',
            'parent': 'fr_asso',
        }

    @template('gp', 'account.account')
    def _get_gp_account_account(self):
        return super()._get_account_account('fr_comp')

    @template('gp_asso', 'account.account')
    def _get_gp_asso_account_account(self):
        return super()._get_account_account('fr_asso')

    def _get_account_tax_group(self, template_code):
        if template_code in ('gp', 'gp_asso'):
            return {}
        return super()._get_account_tax_group(template_code)

    @template('gp', 'account.tax.group')
    def _get_gp_account_tax_group(self):
        return super()._get_account_tax_group('fr_comp')

    @template('gp_asso', 'account.tax.group')
    def _get_gp_asso_account_tax_group(self):
        return super()._get_account_tax_group('fr_asso')

    def _get_account_tax(self, template_code):
        if template_code in ('gp', 'gp_asso'):
            return {}
        return super()._get_account_tax(template_code)

    @template('gp', 'account.tax')
    def _get_gp_account_tax(self):
        account_tax = super()._get_account_tax('fr_comp')
        for xmlid, tax_data in account_tax.items():
            tax_data['active'] = xmlid in GP_ACTIVES_TAXES
            tax_data.update(GP_ACTIVES_TAXES.get(xmlid, {}))
        return account_tax

    @template('gp_asso', 'account.tax')
    def _get_gp_asso_account_tax(self):
        account_tax = super()._get_account_tax('fr_asso')
        for xmlid, tax_data in account_tax.items():
            tax_data['active'] = xmlid in GP_ACTIVES_TAXES
            tax_data.update(GP_ACTIVES_TAXES.get(xmlid, {}))
        return account_tax

    @template('gp_asso', 'account.fiscal.position')
    def _get_gp_asso_account_fiscal_position(self):
        return super()._get_account_fiscal_position('gp')

    def _deref_account_tags(self, template_code, tax_data):
        if template_code == 'gp':
            template_code = 'fr_comp'
        return super()._deref_account_tags(template_code, tax_data)

    # @template('gp', 'account.depreciation.model')
    # def _get_gp_account_depreciation_model(self):
    #     if 'account.depreciation.model' in self.env:
    #         return self._get_account_asset('fr_comp')

    def _post_load_data(self, template_code, company, template_data):
        super()._post_load_data(template_code, company, template_data)
        if template_code in ('gp', 'gp_asso'):
            if not company.account_sale_tax_id.active:
                company.account_sale_tax_id = self.ref('tva_specifique')
            if not company.account_purchase_tax_id.active:
                company.account_purchase_tax_id = self.ref('tva_acq_specifique')
