from odoo.exceptions import UserError

from . import controllers
from . import demo
from . import models
from . import wizard


def _pre_init_hook(env):
    """The invoices and payments a PT company already has were not numbered nor signed, and cannot be afterwards."""
    in_pt_company = ('company_id.account_fiscal_country_id.code', '=', 'PT')
    invoices = env['account.move'].search([
        in_pt_company,
        ('move_type', 'in', env['account.move'].get_sale_types(include_receipts=True)),
        ('state', 'in', ('posted', 'cancel')),
    ])
    payments = env['account.payment'].search([
        in_pt_company,
        ('payment_type', '=', 'inbound'),
        ('state', '!=', 'draft'),
    ])
    if invoices or payments:
        raise UserError(env._(
            "The Portuguese certification cannot be installed: these companies already have customer invoices "
            "or payments: %(companies)s. Install it on a database without any.",
            companies=(invoices.company_id | payments.company_id).mapped('name'),
        ))


def _post_init_hook(env):
    env['res.groups']._activate_group_account_secured()

    for company in env['res.company'].search([('chart_template', '=', 'pt')], order="parent_path"):
        env['account.chart.template']._l10n_pt_load_certification_tax_data(company)
