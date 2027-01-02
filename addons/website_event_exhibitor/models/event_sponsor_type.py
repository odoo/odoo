# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re

from odoo import api, fields, models
from odoo.tools import html_translate
from odoo.tools.image import hex_to_rgb, rgb_to_hex


class EventSponsorType(models.Model):
    _name = 'event.sponsor.type'
    _description = 'Event Sponsor Level'
    _order = "sequence"

    def _default_sequence(self):
        return (self.search([], order="sequence desc", limit=1).sequence or 0) + 1

    name = fields.Char('Sponsor Level', required=True, translate=True)
    website_title = fields.Html(
        'Website Title', compute='_compute_website_title', store=True, readonly=False,
        copy=False, translate=html_translate)
    sequence = fields.Integer('Sequence', default=_default_sequence)
    bg_color = fields.Char('Badge Color', required=True, default='#000000')
    text_color = fields.Char('Badge Text Color', compute='_compute_text_color')

    @api.depends('name')
    def _compute_website_title(self):
        """ The website shows the name, until its title is styled from the editor. """
        self.website_title = False

    @api.depends('bg_color')
    def _compute_text_color(self):
        """ White if its WCAG contrast ratio with the badge color is above 3, like on the
        website buttons (see `color-contrast` in Bootstrap). Otherwise, the badge color
        shaded by 60%, like the `text-emphasis` colors of Bootstrap. """
        for sponsor_type in self:
            sponsor_type.text_color = '#FFFFFF'
            if not re.fullmatch(r'#[0-9a-fA-F]{6}', sponsor_type.bg_color or ''):
                continue
            rgb = hex_to_rgb(sponsor_type.bg_color)
            red, green, blue = (
                channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
                for channel in (value / 255 for value in rgb)
            )
            luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
            if 1.05 / (luminance + 0.05) <= 3:
                sponsor_type.text_color = rgb_to_hex([round(value * 0.4) for value in rgb])
