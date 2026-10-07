from . import models
from . import tools
from . import wizard


def _l10n_tr_edi_post_init(env):
    env["res.lang"]._activate_and_install_lang("tr_TR")
    # is_company is stored: partners created before the install keep the value of the
    # previous compute, and its dependencies only trigger on later changes.
    partners = env['res.partner'].search([('country_id.code', '=', 'TR')])
    env.add_to_compute(partners._fields['is_company'], partners)
    partners.flush_recordset(['is_company'])


def uninstall_hook(env):
    env["res.partner"]._clear_removed_edi_formats("ubl_tr")
