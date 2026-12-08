# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class Department(models.Model):
    _inherit = 'hr.department'

    def name_get(self):
        # Get department name using superuser, because model is not accessible
        # for portal users
        if not self.env.su and self.env.user.share:
            other_departments = self - self.sudo().filtered_domain([('jobs_ids.website_published', '=', True)])
            if other_departments:
                raise self.env['ir.rule']._make_access_error('read', other_departments)
        self_sudo = self.sudo()
        return super(Department, self_sudo).name_get()
