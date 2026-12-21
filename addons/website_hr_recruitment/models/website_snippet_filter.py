# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class WebsiteSnippetFilter(models.Model):
    _inherit = 'website.snippet.filter'

    def _get_hardcoded_sample(self, model):
        samples = super()._get_hardcoded_sample(model)
        if model._name == 'hr.job':
            data = [{
                'name': self.env._("Sales Representative"),
                'description': self.env._("Build strong relations with our customers and help them find the solutions they need."),
                'no_of_recruitment': 2,
            }, {
                'name': self.env._("Software Developer"),
                'description': self.env._("Design, build and maintain the applications that our customers use every day."),
                'no_of_recruitment': 3,
            }, {
                'name': self.env._("Marketing Intern"),
                'description': self.env._("Help our marketing team to plan campaigns and create content for our social media."),
                'no_of_recruitment': 1,
            }, {
                'name': self.env._("Customer Support Agent"),
                'description': self.env._("Answer the questions of our customers and solve their problems quickly and with care."),
                'no_of_recruitment': 2,
            }, {
                'name': self.env._("Graphic Designer"),
                'description': self.env._("Create visuals for our website, our products and our marketing campaigns."),
                'no_of_recruitment': 1,
            }, {
                'name': self.env._("Accountant"),
                'description': self.env._("Manage the accounts of the company and prepare the financial reports."),
                'no_of_recruitment': 1,
            }]
            samples = [
                {**samples[index % len(samples)], **data[index % len(data)]}
                for index in range(max(len(samples), len(data)))
            ]
        return samples
