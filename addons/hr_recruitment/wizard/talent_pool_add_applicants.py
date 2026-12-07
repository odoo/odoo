from odoo import fields, models, Command


class TalentPoolAddApplicants(models.TransientModel):
    _name = "talent.pool.add.applicants"
    _description = "Add applicants to talent pool"
    applicant_ids = fields.Many2many(
        "hr.applicant",
        string="Applicants",
        ui_required=True,
    )
    talent_pool_ids = fields.Many2many("hr.talent.pool", string="Talent Pool")
    categ_ids = fields.Many2many(
        "hr.applicant.category",
        string="Tags",
    )

    def _add_applicants_to_pool(self):
        applicants = self.applicant_ids.mapped(
            lambda applicant: applicant.pool_applicant_id or applicant
        )
        talents = applicants.filtered("talent_pool_ids")
        talents.write(
            {
                "talent_pool_ids": [
                    Command.link(talent_pool.id) for talent_pool in self.talent_pool_ids
                ],
                "categ_ids": [Command.link(categ.id) for categ in self.categ_ids],
            }
        )
        applicants -= talents
        if not applicants:
            return talents

        # copy one by one, as attachment_indexation only keeps the text of the last copied file
        attachments_by_applicant = (
            self.env["ir.attachment"]
            .concat(*(attachment.copy() for attachment in applicants.attachment_ids))
            .grouped("res_id")
        )
        vals_list = applicants.with_context(
            no_copy_in_partner_name=True, active_test=False
        ).copy_data(
            {
                "job_id": False,
                "pool_applicant_id": False,
                "talent_pool_ids": [Command.set(self.talent_pool_ids.ids)],
            }
        )
        for applicant, vals in zip(applicants, vals_list):
            attachments = attachments_by_applicant.get(
                applicant.id, self.env["ir.attachment"]
            )
            vals["attachment_ids"] = [
                Command.link(attachment.id) for attachment in attachments
            ]
            vals["categ_ids"] = [
                Command.set((applicant.categ_ids | self.categ_ids).ids)
            ]
        new_talents = (
            self.env["hr.applicant"]
            .with_context(no_copy_in_partner_name=True)
            .create(vals_list)
        )
        # create links a talent to itself only if it has a pool, linking it here raises the missing pool error
        for talent in new_talents.filtered(lambda talent: not talent.pool_applicant_id):
            talent.pool_applicant_id = talent
        for applicant, talent in zip(applicants, new_talents):
            applicant.pool_applicant_id = talent
        return talents + new_talents

    def action_add_applicants_to_pool(self):
        talents = self.sudo()._add_applicants_to_pool()
        if len(talents) == 1:
            return {
                "type": "ir.actions.act_window",
                "res_model": "hr.applicant",
                "view_mode": "form",
                "views": [
                    (
                        self.env.ref("hr_recruitment.hr_applicant_view_form").id,
                        "form",
                    )
                ],
                "target": "current",
                "res_id": talents.id,
            }
        if not talents:
            return {
                "type": "ir.actions.client",
                "tag": "soft_reload",
            }
        message = self.env._(
                "Added the following talents to %(talent_pools)s: %(talent_names)s.",
                talent_pools=", ".join(self.talent_pool_ids.mapped('name')),
                talent_names=", ".join(talents.mapped('partner_name')),
            )
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': self.env._("Talents Added To Talent Pool(s)"),
                'type': 'success',
                'message': message,
                'sticky': False,
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }
