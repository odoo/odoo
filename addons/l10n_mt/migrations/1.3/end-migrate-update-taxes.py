from odoo import api, Command, SUPERUSER_ID

OLD_TAXES = (
    'VAT_P_IN_MT_RC_0_IC_G', 'VAT_P_IN_MT_RC_0_IC_CG', 'VAT_P_IN_MT_RC_0_S_EU',
    'VAT_P_IN_MT_RC_0_DOM', 'VAT_P_IN_MT_IC_NEU_0_EU', 'VAT_P_IN_MT_IC_NEU_0_OTHER',
)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for company in env['res.company'].search([('chart_template', '=', 'mt')], order='parent_path'):
        old_taxes = env['account.tax']
        for xmlid in OLD_TAXES:
            old_taxes |= env.ref(f'account.{company.id}_{xmlid}', raise_if_not_found=False) or env['account.tax']
        old_taxes.write({'active': False, 'original_tax_ids': [Command.clear()]})
        env['account.chart.template'].try_loading('mt', company)
