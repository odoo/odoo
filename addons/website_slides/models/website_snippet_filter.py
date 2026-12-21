# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.tools import BinaryBytes


class WebsiteSnippetFilter(models.Model):
    _inherit = 'website.snippet.filter'

    def _get_hardcoded_sample(self, model):
        samples = super()._get_hardcoded_sample(model)
        if model._name == 'slide.channel':
            data = [{
                'name': self.env._("Basics of Gardening"),
                'description_short': self.env._("Learn how to take care of your favorite trees and plants."),
                'image_1920': BinaryBytes(b"/website_slides/static/src/img/channel_demo_gardening.jpg"),
                'total_slides': 8,
                'total_time': 2.5,
            }, {
                'name': self.env._("Basics of Furniture Creation"),
                'description_short': self.env._("Discover the tools and techniques to build your own furniture."),
                'image_1920': BinaryBytes(b"/website_slides/static/src/img/channel_demo_furniture_2.jpg"),
                'total_slides': 12,
                'total_time': 4.0,
            }, {
                'name': self.env._("Taking Care of Trees"),
                'description_short': self.env._("Know when and how to water, prune and protect your trees."),
                'image_1920': BinaryBytes(b"/website_slides/static/src/img/channel_demo_gardening_2.jpg"),
                'total_slides': 6,
                'total_time': 1.5,
            }, {
                'name': self.env._("Choose Your Wood"),
                'description_short': self.env._("Compare the types of wood and select the correct one for your project."),
                'image_1920': BinaryBytes(b"/website_slides/static/src/img/channel_demo_tree_1.jpg"),
                'total_slides': 5,
                'total_time': 1.0,
            }, {
                'name': self.env._("DIY Furniture"),
                'description_short': self.env._("Follow step-by-step guides to make furniture for your home."),
                'image_1920': BinaryBytes(b"/website_slides/static/src/img/channel_demo_furniture_3.jpg"),
                'total_slides': 10,
                'total_time': 3.0,
            }, {
                'name': self.env._("Trees, Wood and Gardens"),
                'description_short': self.env._("Get a complete overview from the tree in the garden to the wood in the workshop."),
                'image_1920': BinaryBytes(b"/website_slides/static/src/img/channel_demo_gardening_3.jpg"),
                'total_slides': 15,
                'total_time': 5.5,
            }]
            samples = [
                {**samples[index % len(samples)], **data[index % len(data)]}
                for index in range(max(len(samples), len(data)))
            ]
        return samples
