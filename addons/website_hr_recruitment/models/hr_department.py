# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import functools

from odoo import models


class Department(models.Model):
    _inherit = 'hr.department'

    def _compute_display_name(self):
        # Only for the departments of published jobs
        if not self.env.su and self.env.user.share and (result := self._check_access_published_jobs()):
            raise result[1]()
        # Get department name using superuser, because model is not accessible for portal users
        super(Department, self.sudo())._compute_display_name()

    def _check_access(self, operation):
        result = super()._check_access(operation)
        # The model is only accessible for portal and public users for the departments of published jobs
        if not result and operation == 'read' and not self.env.su and self.env.user.share:
            result = self._check_access_published_jobs()
        return result

    def _check_access_published_jobs(self):
        other_departments = self - self.sudo().filtered_domain([('jobs_ids.website_published', '=', True)])
        if other_departments:
            return other_departments, functools.partial(self.env['ir.rule']._make_access_error, 'read', other_departments)
        return None
