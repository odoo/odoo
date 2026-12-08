# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class Department(models.Model):
    _inherit = 'hr.department'

    def _compute_display_name(self):
        # Only for the departments of published jobs
        if not self.env.su and self.env.user.share:
            self._check_access_published_jobs()
        # Get department name using superuser, because model is not accessible for portal users
        super(Department, self.sudo())._compute_display_name()

    def check_access_rule(self, operation):
        super().check_access_rule(operation)
        # The model is only accessible for portal and public users for the departments of published jobs
        if operation == 'read' and not self.env.su and self.env.user.share:
            self._check_access_published_jobs()

    def _check_access_published_jobs(self):
        other_departments = self - self.sudo().filtered_domain([('jobs_ids.website_published', '=', True)])
        if other_departments:
            raise self.env['ir.rule']._make_access_error('read', other_departments)
