# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.tools.mail import email_normalize
from odoo.tools.translate import _


class EventTrackSpeaker(models.Model):
    _name = "event.track.speaker"
    _inherit = ['mail.thread', 'avatar.mixin']
    _description = 'Event Track Speaker'
    _order = 'track_id, sequence, id'

    partner_id = fields.Many2one('res.partner', 'Contact', index='btree_not_null')
    track_id = fields.Many2one('event.track', 'Track', required=True, index=True, ondelete='cascade')
    sequence = fields.Integer('Sequence', default=10)

    # speaker information
    name = fields.Char(
        string='Name', compute='_compute_name',
        readonly=False, store=True, copy=True)
    email = fields.Char(
        string='Email', compute='_compute_email',
        readonly=False, store=True, copy=True)
    phone = fields.Char(
        string='Phone', compute='_compute_phone',
        readonly=False, store=True, copy=True)
    biography = fields.Html(
        string='Biography', compute='_compute_biography',
        sanitize_attributes=False,
        readonly=False, store=True, copy=True)
    function = fields.Char(
        'Job Position', compute='_compute_function',
        store=True, readonly=False, copy=True)
    company_name = fields.Char(
        'Company Name', compute='_compute_company_name',
        readonly=False, store=True, copy=True)
    tag_line = fields.Char(
        'Tag Line', compute='_compute_tag_line',
        help='Description of the partner (name, job title and company name)')
    image_1920 = fields.Image(
        string="Speaker Photo", compute="_compute_image_1920",
        readonly=False, store=True, copy=True)
    # contact information
    contact_email = fields.Char(
        string='Contact Email', compute='_compute_contact_email',
        readonly=False, store=True, copy=True)
    contact_phone = fields.Char(
        string='Contact Phone', compute='_compute_contact_phone',
        readonly=False, store=True, copy=True)

    # SPEAKER
    @api.depends('partner_id')
    def _compute_name(self):
        for speaker in self:
            if speaker.partner_id:
                speaker.name = speaker.partner_id.name

    @api.depends('partner_id')
    def _compute_email(self):
        for speaker in self:
            if speaker.partner_id:
                speaker.email = speaker.partner_id.email

    @api.depends('partner_id')
    def _compute_phone(self):
        for speaker in self:
            if speaker.partner_id:
                speaker.phone = speaker.partner_id.phone

    @api.depends('partner_id')
    def _compute_biography(self):
        for speaker in self:
            if speaker.partner_id:
                speaker.biography = speaker.partner_id.website_description

    @api.depends('partner_id')
    def _compute_function(self):
        for speaker in self:
            if speaker.partner_id:
                speaker.function = speaker.partner_id.function

    @api.depends('partner_id', 'partner_id.is_company')
    def _compute_company_name(self):
        for speaker in self:
            if speaker.partner_id:
                partner = speaker.partner_id
                speaker.company_name = partner.name if partner.is_company else partner.parent_id.name

    @api.depends('name', 'function', 'company_name')
    def _compute_tag_line(self):
        for speaker in self:
            if not speaker.name:
                speaker.tag_line = False
                continue

            tag_line = speaker.name
            if speaker.function:
                if speaker.company_name:
                    tag_line = _('%(name)s, %(function)s at %(company)s',
                                 name=speaker.name,
                                 function=speaker.function,
                                 company=speaker.company_name
                                )
                else:
                    tag_line = '%s, %s' % (speaker.name, speaker.function)
            elif speaker.company_name:
                tag_line = _('%(name)s from %(company)s',
                             name=tag_line,
                             company=speaker.company_name
                            )
            speaker.tag_line = tag_line

    @api.depends('partner_id')
    def _compute_image_1920(self):
        for speaker in self:
            if speaker.partner_id:
                speaker.image_1920 = speaker.partner_id.image_1920

    # CONTACT

    @api.depends('partner_id', 'partner_id.email')
    def _compute_contact_email(self):
        for speaker in self:
            if speaker.partner_id:
                speaker.contact_email = speaker.partner_id.email

    @api.depends('partner_id', 'partner_id.phone')
    def _compute_contact_phone(self):
        for speaker in self:
            if speaker.partner_id:
                speaker.contact_phone = speaker.partner_id.phone

    # CRUD

    @api.model_create_multi
    def create(self, vals_list):
        return super(EventTrackSpeaker, self.with_context(
            mail_create_nolog=True, mail_create_nosubscribe=True,
        )).create(vals_list)

    # TOOLS

    def _get_mail_email_fname(self):
        """ Name of the email field to use to reach this speaker: contact_email
        first, then email. False if none is valid. """
        self.ensure_one()
        return next(
            (fname for fname in ('contact_email', 'email') if email_normalize(self[fname])),
            False,
        )
