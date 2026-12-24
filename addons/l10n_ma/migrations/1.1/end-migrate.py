# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    # The lines of the old VAT form are gone and their tags are archived. Move the journal items to the line of the
    # same rate, so the past periods still add up.
    tags = {
        tag.with_context(lang='en_US').name: tag.id
        for tag in env['account.account.tag'].with_context(active_test=False).search([
            ('country_id', '=', env.ref('base.ma').id),
            ('applicability', '=', 'taxes'),
        ])
    }
    for old_line, new_line in (
        ('84', '104'), ('105', '118'), ('107', '119'), ('110', '119'), ('111', '119'), ('114', '119'), ('115', '119'),
        ('116', '119'), ('144', '153'), ('147', '135'), ('148', '135'), ('151', '139'), ('152', '139'),
    ):
        for suffix in ('B', 'T'):
            if (old_tag_id := tags.get(old_line + suffix)) and (new_tag_id := tags.get(new_line + suffix)):
                cr.execute("""
                    INSERT INTO account_account_tag_account_move_line_rel (account_move_line_id, account_account_tag_id)
                         SELECT account_move_line_id, %(new_tag_id)s
                           FROM account_account_tag_account_move_line_rel
                          WHERE account_account_tag_id = %(old_tag_id)s
                    ON CONFLICT DO NOTHING;
                    DELETE FROM account_account_tag_account_move_line_rel WHERE account_account_tag_id = %(old_tag_id)s;
                """, {'old_tag_id': old_tag_id, 'new_tag_id': new_tag_id})
    env.invalidate_all()

    # Give the taxes the tags of the new lines.
    # Branches are updated with their parent company.
    for company in env['res.company'].search([('chart_template', '=', 'ma'), ('parent_id', '=', False)]):
        env['account.chart.template'].try_loading('ma', company, force_create=False)
