# Part of Odoo. See LICENSE file for full copyright and licensing details.
from . import controllers
from . import models
from . import wizard


def _l10n_my_edi_post_init(env):
    # The Malaysian tax types are computed: set them on the taxes created before this module was installed.
    taxes = env['account.tax'].with_context(active_test=False).search([('country_code', '=', 'MY')])
    taxes._compute_tax_category_id()
