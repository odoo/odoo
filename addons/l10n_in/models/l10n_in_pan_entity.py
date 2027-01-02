from stdnum.in_ import pan
from odoo import api, fields, models, _

from odoo.exceptions import ValidationError


class L10nInPanEntity(models.Model):
    _name = 'l10n_in.pan.entity'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _description = 'Indian PAN Entity'
    _rec_name = 'pan_number'
    _rec_names_search = ('pan_number', 'legal_name')

    pan_number = fields.Char(string="PAN", tracking=1, required=True)
    type = fields.Selection([
        ('a', 'Association of Persons'),
        ('b', 'Body of Individuals'),
        ('c', 'Company'),
        ('f', 'Firms'),
        ('g', 'Government'),
        ('h', 'Hindu Undivided Family'),
        ('j', 'Artificial Judicial Person'),
        ('l', 'Local Authority'),
        ('p', 'Individual'),
        ('t', 'Association of Persons for a Trust'),
        ('k', 'Krish (Trust Krish)'),
    ], compute='_compute_type', readonly=True, store=True)
    legal_name = fields.Char(string="Name as per PAN", tracking=1)
    # Set when a matching GSTIN becomes available to fetch the legal name, cleared once fetched.
    legal_name_sync_pending = fields.Boolean(copy=False)
    partner_ids = fields.One2many(
        comodel_name='res.partner',
        inverse_name='l10n_in_pan_entity_id',
        string="Partners",
        ui_domain="[('l10n_in_pan_entity_id', '=', False), '|', ('has_vat', '=', False), ('vat', 'like', pan_number)]"
    )
    tds_deduction = fields.Selection([
        ('normal', 'Normal'),
        ('lower', 'Lower'),
        ('higher', 'Higher'),
        ('no', 'No'),
    ], string="TDS Deduction", default='normal', tracking=2)
    tds_certificate = fields.Binary(string="TDS Certificate", copy=False)

    # MSME/Udyam Registration details
    msme_type = fields.Selection([
        ("micro", "Micro"),
        ("small", "Small"),
        ("medium", "Medium")
    ], string="MSME/Udyam Registration Type", copy=False)
    msme_number = fields.Char(string="MSME/Udyam Registration Number", copy=False)

    _pan_number_uniq = models.Constraint(
        'unique (pan_number)',
        'A PAN Entity with same PAN Number already exists.',
    )

    @api.constrains('pan_number')
    def _check_pan_name(self):
        if 'import_file' in self.env.context:
            return
        for record in self:
            if record.pan_number and not pan.is_valid(record.pan_number):
                raise ValidationError(_("The entered PAN %s seems invalid. Please enter a valid PAN.", record.pan_number))

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for record in records:
            record.pan_number = record.pan_number.upper()
        return records

    def write(self, vals):
        if vals.get('pan_number'):
            vals['pan_number'] = vals['pan_number'].upper()
        res = super().write(vals)
        if vals.get('tds_certificate'):
            for rec in self:
                rec.message_post(
                    body=_("TDS Certificate Added"),
                    message_type='notification',
                    subtype_xmlid='mail.mt_note',
                    attachments=[(rec.tds_certificate.filename, rec.tds_certificate.content)]
                )
        return res

    @api.depends('pan_number', 'legal_name')
    def _compute_display_name(self):
        for record in self:
            record.display_name = f"{record.pan_number} - {record.legal_name}" if record.legal_name else record.pan_number

    @api.depends('pan_number')
    def _compute_type(self):
        for record in self:
            if record.pan_number:
                if pan.is_valid(record.pan_number):
                    record.type = record.pan_number[3].lower()
                else:
                    record.type = False

    @api.model
    def _cron_fetch_legal_name(self):
        if 'iap.autocomplete.api' not in self.env:
            return
        pans_to_sync = self.search([('legal_name_sync_pending', '=', True)])
        IrCron = self.env['ir.cron']
        IrCron._commit_progress(remaining=len(pans_to_sync))
        for pan_entity in pans_to_sync:
            partner = pan_entity.partner_ids.filtered(lambda p: p._l10n_in_has_gstin_of_pan(pan_entity))[:1]
            vals = {'legal_name_sync_pending': False}
            if not pan_entity.legal_name and partner:
                response, error = self.env['iap.autocomplete.api']._request_partner_autocomplete(  # noqa: OLS03001 (partner_autocomplete checked above)
                    'enrich_by_gst', {'gst': partner.vat},
                )
                if error or response.get('credit_error'):
                    # Connection, token or credit problem: the next calls would fail the same way.
                    # Stop and keep the flags to retry at the next trigger.
                    IrCron._commit_progress(remaining=0)
                    return
                if not response.get('error'):
                    vals['legal_name'] = (response.get('data') or {}).get('l10n_in_pan_legal_name') or False
            pan_entity.write(vals)
            if not IrCron._commit_progress(1):
                break
