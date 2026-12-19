"""Source-bound approvals and one permanent native QWeb artifact per version."""
from hashlib import sha256

from odoo import api, Command, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

MANAGER = 'mg_maritime_documents.group_document_manager'
KINDS = [('charter', 'Charter Party'), ('recap', 'Fixture Recap'), ('booking', 'Booking Note'),
    ('instructions', 'Shipping Instructions'), ('bl', 'Bill of Lading'), ('waybill', 'Sea Waybill'),
    ('manifest', 'Cargo Manifest'), ('mate', 'Mate’s Receipt'), ('nor', 'Notice of Readiness'),
    ('sof', 'Statement of Facts'), ('tally', 'Tally Sheet'), ('survey', 'Cargo Survey Report'),
    ('stowage', 'Stowage Plan'), ('delivery', 'Delivery Order'), ('loi', 'Letter of Indemnity'),
    ('protest', 'Protest Letter'), ('damage', 'Damage Report'), ('clearance', 'Port Clearance'),
    ('bunker', 'Bunker Delivery Note'), ('origin', 'Certificate of Origin'), ('other', 'Other')]


class DocumentType(models.Model):
    _name = 'mg.maritime.document.type'
    _description = 'Dated Maritime Issuing Authority Version'
    _inherit = 'mg.company.mixin'
    _check_company_auto = True

    name = fields.Char(required=True)
    code = fields.Char(required=True, index=True)
    version = fields.Integer(default=1, required=True)
    kind = fields.Selection(KINDS, required=True)
    authority_reference = fields.Text(required=True)
    issuer_ids = fields.Many2many('res.users', string='Authorized Issuers', required=True)
    effective_from = fields.Date(required=True)
    effective_until = fields.Date()
    _version_unique = models.Constraint('UNIQUE(company_id, code, version)', 'Issuing authority versions must be unique.')
    _version_positive = models.Constraint('CHECK(version > 0)', 'Authority version must be positive.')

    @api.constrains('issuer_ids', 'company_id', 'effective_from', 'effective_until', 'authority_reference')
    def _check_authority(self):
        for record in self:
            if not record.issuer_ids or not (record.authority_reference or '').strip():
                raise ValidationError(_('Configure explicit issuing authority and internal authorized issuers.'))
            if record.effective_until and record.effective_until < record.effective_from:
                raise ValidationError(_('Authority expiry cannot precede its effective start.'))
            for user in record.issuer_ids:
                if user.share or record.company_id not in user.company_ids or not user.has_group(MANAGER):
                    raise ValidationError(_('Issuers must be internal document managers authorized for this company.'))

    def write(self, vals):
        self.check_access('write'); self.lock_for_update()
        # Existence-only integrity lookup. Authority used in a submitted source
        # is permanent even when that source is outside this manager's scope.
        if self.env['mg.maritime.document'].sudo().with_context(active_test=False).search_count([
                ('type_id', 'in', self.ids), ('approval_revision', '>', 0)]):
            raise UserError(_('Create another authority version instead of rewriting submitted document authority.'))
        return super().write(vals)


class Document(models.Model):
    _name = 'mg.maritime.document'
    _inherit = 'mg.approval.mixin'
    _description = 'Controlled Maritime Document Version'
    _order = 'id desc'
    _check_company_auto = True

    active = fields.Boolean(default=True)
    type_id = fields.Many2one('mg.maritime.document.type', required=True, check_company=True, ondelete='restrict')
    vessel_id = fields.Many2one('mg.vessel', required=True, check_company=True, ondelete='restrict', index=True)
    voyage_id = fields.Many2one('mg.voyage', check_company=True, ondelete='restrict', index=True)
    approval_voyage_id = fields.Many2one('mg.voyage', related='voyage_id', store=True,
        readonly=True, default=None, check_company=True)
    port_call_id = fields.Many2one('mg.voyage.port.call', check_company=True, ondelete='restrict', index=True)
    shipment_id = fields.Many2one('mg.shipment', check_company=True, ondelete='restrict', index=True)
    title = fields.Char(required=True, tracking=True)
    content = fields.Text(required=True, tracking=True)
    document_language = fields.Selection([('en_US', 'English'), ('ar_001', 'Arabic')],
        required=True, default='en_US')
    revision = fields.Integer(readonly=True, copy=False, required=True, default=1)
    previous_id = fields.Many2one('mg.maritime.document', readonly=True, copy=False, check_company=True, ondelete='restrict')
    revision_reason = fields.Text(readonly=True, copy=False)
    next_revision_note = fields.Text(copy=False)
    captured_vessel_ids = fields.Many2many('mg.vessel', readonly=True, copy=False, check_company=True)
    sealed = fields.Boolean(readonly=True, copy=False)
    rendering = fields.Boolean(readonly=True, copy=False)
    artifact_id = fields.Many2one('ir.attachment', readonly=True, copy=False, check_company=True, ondelete='restrict')
    artifact_sha256 = fields.Char(readonly=True, copy=False)
    issued_at = fields.Datetime(readonly=True, copy=False)
    issued_by_id = fields.Many2one('res.users', readonly=True, copy=False, ondelete='restrict')
    issue_payload = fields.Json(readonly=True, copy=False)
    cancellation_note = fields.Text(copy=False)
    cancelled_at = fields.Datetime(readonly=True, copy=False)
    cancelled_by_id = fields.Many2one('res.users', readonly=True, copy=False, ondelete='restrict')
    amount = fields.Monetary(readonly=True, default=0)
    state = fields.Selection(selection_add=[('issued', 'Issued'), ('replaced', 'Replaced')],
        ondelete={'issued': 'set default', 'replaced': 'set default'})
    _reference_revision_unique = models.Constraint('UNIQUE(company_id, name, revision)', 'Document versions must be unique.')
    _successor_unique = models.Constraint('UNIQUE(previous_id)', 'A document version has only one direct successor.')
    _revision_positive = models.Constraint('CHECK(revision > 0)', 'Document revision must be positive.')

    def _controls(self):
        return {'revision', 'previous_id', 'revision_reason', 'captured_vessel_ids', 'sealed', 'rendering', 'approval_voyage_id',
            'artifact_id', 'artifact_sha256', 'issued_at', 'issued_by_id', 'issue_payload', 'cancelled_at',
            'cancelled_by_id', 'amount', 'currency_id', 'create_uid', 'create_date', 'write_uid', 'write_date'}

    def _approval_material_fields(self):
        return super()._approval_material_fields() | {'name', 'type_id', 'vessel_id', 'voyage_id',
            'port_call_id', 'shipment_id', 'title', 'content', 'document_language'}

    def _validate_sources(self):
        for record in self:
            for source in (record.vessel_id, record.voyage_id, record.port_call_id, record.shipment_id, record.type_id):
                source.check_access('read')
                if source and source.company_id != record.company_id:
                    raise ValidationError(_('Document sources must belong to one legal entity.'))
            if record.voyage_id and record.voyage_id.vessel_id != record.vessel_id:
                raise ValidationError(_('The source voyage must use this vessel.'))
            if record.port_call_id and record.port_call_id.voyage_id != record.voyage_id:
                raise ValidationError(_('The source port call must belong to this voyage.'))
            if not (record.content or '').strip() or not (record.title or '').strip():
                raise ValidationError(_('Supply the complete document title and content for review.'))

    @api.constrains('company_id', 'type_id', 'vessel_id', 'voyage_id', 'port_call_id', 'shipment_id', 'title', 'content')
    def _check_sources(self):
        self._validate_sources()

    def _capture_scope(self):
        self.check_access('write'); self.lock_for_update()
        for record in self:
            record._validate_sources()
            record.vessel_id.check_access('write'); record.vessel_id.lock_for_update()
            assets = set(record.captured_vessel_ids.ids) | set(record.vessel_id.ids)
            if record.voyage_id:
                assets.update(record.voyage_id._mg_cargo_capture_vessel_ids())
            if record.shipment_id:
                record.shipment_id._lock_operations()
                record.shipment_id._touch_operation_revision()
                allocations = record.shipment_id._mg_allocation_candidates()
                allocations.check_access('read')
                for voyage in allocations.voyage_id.sorted('id'):
                    assets.update(voyage._mg_cargo_capture_vessel_ids())
                fixture = record.shipment_id.fixture_id
                fixture.check_access('read')
                assets.update(fixture.vessel_ids.ids)
            vessels = self.env['mg.vessel'].with_context(active_test=False).browse(sorted(assets))
            vessels.check_access('read')
            if any(v.company_id != record.company_id for v in vessels):
                raise ValidationError(_('All captured document vessels must belong to its legal entity.'))
            super(Document, record).write({'captured_vessel_ids': [Command.set(vessels.ids)]})

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for values in vals_list:
            if self._controls() & values.keys() or any('default_' + key in self.env.context for key in self._controls()):
                raise AccessError(_('Document versions, artifacts and issue provenance are server controlled.'))
            if values.get('name', 'New') not in ('New', False):
                raise AccessError(_('Document numbering is generated by the server.'))
            values = dict(values)
            identifier = values.get('vessel_id', self.env.context.get('default_vessel_id'))
            if type(identifier) is not int or identifier <= 0:
                raise ValidationError(_('Select an existing vessel.'))
            vessel = self.env['mg.vessel'].browse(identifier).exists()
            if not vessel:
                raise ValidationError(_('Select an existing vessel.'))
            vessel.check_access('read')
            if values.get('company_id') and values['company_id'] != vessel.company_id.id:
                raise ValidationError(_('Document company must match its vessel.'))
            values.update(company_id=vessel.company_id.id, vessel_id=vessel.id, amount=0,
                currency_id=vessel.company_id.currency_id.id,
                approval_voyage_id=values.get('voyage_id', self.env.context.get('default_voyage_id')) or False,
                name=self.env['ir.sequence'].with_company(vessel.company_id).next_by_code(self._name))
            if not values['name']:
                raise UserError(_('Configure document numbering before creating a document.'))
            prepared.append(values)
        records = super().create(prepared)
        records._capture_scope()
        return records

    def write(self, vals):
        if self._controls() & vals.keys() or {'company_id', 'name', 'vessel_id', 'voyage_id', 'port_call_id', 'shipment_id'} & vals.keys():
            raise AccessError(_('Document identities, sources and issued artifacts are permanent.'))
        if self._approval_material_fields() & vals.keys():
            self.check_access('write'); self.lock_for_update()
            if any(r.sealed or r.state not in ('draft', 'rejected') for r in self):
                raise UserError(_('Preserve approved document terms and create a new version.'))
        if any(r.state in ('replaced', 'cancelled') for r in self) and set(vals) - {'active'}:
            raise UserError(_('Cancelled and replaced versions are immutable archive records.'))
        return super().write(vals)

    def _approval_material_payload(self):
        self = self.with_context(lang=False)
        self.ensure_one(); self._validate_sources()
        payload = super()._approval_material_payload()
        authority = self.type_id
        payload.update(revision=self.revision, previous_id=self.previous_id.id or False,
            revision_reason=self.revision_reason, captured_vessel_ids=sorted(self.captured_vessel_ids.ids),
            authority={'id': authority.id, 'name': authority.name, 'kind': authority.kind,
                'code': authority.code, 'version': authority.version, 'reference': authority.authority_reference,
                'issuer_ids': sorted(authority.issuer_ids.ids),
                'effective_from': fields.Date.to_string(authority.effective_from),
                'effective_until': fields.Date.to_string(authority.effective_until)},
            company_identity={'name': self.company_id.name, 'street': self.company_id.street,
                'city': self.company_id.city, 'country': self.company_id.country_id.name,
                'vat': self.company_id.vat},
            source_labels={'vessel': self.vessel_id.name, 'imo': self.vessel_id.imo_number,
                'voyage': self.voyage_id.name or False, 'shipment': self.shipment_id.name or False})
        return payload

    def _submit_approval(self, emergency=False, revalidation=False):
        self._capture_scope()
        self.type_id.lock_for_update()
        for record in self:
            record._check_effective_authority()
        return super()._submit_approval(emergency=emergency, revalidation=revalidation)

    def _check_effective_authority(self):
        self.ensure_one()
        authority = self.type_id
        authority._check_authority()
        today = fields.Date.today()
        if authority.effective_from > today or (authority.effective_until and authority.effective_until < today):
            raise UserError(_('The configured issuing authority is outside its effective dates.'))

    def _check_approver(self):
        if not self.env.user.has_group(MANAGER):
            raise AccessError(_('Document approval requires the document manager role.'))
        principal, grant = super()._check_approver()
        if not principal.has_group(MANAGER):
            raise AccessError(_('The represented approver must hold document approval authority.'))
        if any(user.partner_id.commercial_partner_id == self.partner_id.commercial_partner_id
                for user in (self.env.user | principal)):
            raise AccessError(_('A document beneficiary or related contact cannot approve its document.'))
        return principal, grant

    def action_approve(self):
        result = super().action_approve()
        for record in self:
            if record._approval_is_valid():
                super(Document, record).write({'sealed': True})
        return result

    def action_reset_approval(self):
        if any(r.sealed for r in self):
            raise UserError(_('Create a new approved version instead of resetting sealed document terms.'))
        return super().action_reset_approval()

    def action_issue(self):
        for record in self:
            with self.env.cr.savepoint():
                record.check_access('write'); record.lock_for_update()
                record._capture_scope()
                record.type_id.lock_for_update()
                record.company_id.lock_for_update()
                record.company_id.partner_id.lock_for_update()
                record._require_approved()
                record._check_effective_authority()
                if (record.state != 'approved' or record.artifact_id or record.env.user == record.create_uid
                        or not self.env.user.has_group(MANAGER) or self.env.user not in record.type_id.issuer_ids
                        or self.env.user.partner_id.commercial_partner_id == record.partner_id.commercial_partner_id):
                    raise AccessError(_('Issuance requires a configured independent issuer and an approved unissued version.'))
                if record.previous_id:
                    record.previous_id.check_access('write'); record.previous_id.lock_for_update()
                    if record.previous_id.state != 'issued':
                        raise UserError(_('Only a still-issued predecessor can be replaced.'))
                issued_at = fields.Datetime.now()
                payload = dict(record.approval_snapshot, issue_actor_id=self.env.uid,
                    issue_actor_name=self.env.user.name, issue_time_utc=fields.Datetime.to_string(issued_at))
                super(Document, record).write({'rendering': True, 'issue_payload': payload})
                # The internal rendering flag is set and cleared in this transaction;
                # no request context can grant access to a fresh legal artifact.
                content, kind = self.env['ir.actions.report'].with_context(
                    force_report_rendering=True, lang=record.document_language)._render_qweb_pdf(
                    'mg_maritime_documents.action_document_pdf', res_ids=record.ids)
                if kind != 'pdf' or not content.startswith(b'%PDF-'):
                    raise UserError(_('A real native PDF renderer is required before issuing a document.'))
                file = self.env['ir.attachment'].create({'name': '%s-r%s.pdf' % (record.name.replace('/', '-'), record.revision),
                    'raw': content, 'type': 'binary', 'mimetype': 'application/pdf',
                    'company_id': record.company_id.id, 'res_model': record._name, 'res_id': record.id})
                if record.shipment_id:
                    self.env['mg.shipment.document']._capture_controlled(record, file)
                file._mg_freeze_controlled_document(record)
                super(Document, record).write({'rendering': False, 'artifact_id': file.id,
                    'artifact_sha256': sha256(content).hexdigest(), 'issued_at': issued_at, 'issued_by_id': self.env.uid})
                record._transition('issued', {'approved'})
                if record.previous_id:
                    record.previous_id._transition('replaced', {'issued'})
                record._log_event('document_issued', 'Stored PDF SHA256 %s' % record.artifact_sha256)
        return True

    def action_download(self):
        self.ensure_one(); self.check_access('read')
        self.artifact_id.check_access('read')
        if not self.artifact_id or sha256(self.artifact_id.raw).hexdigest() != self.artifact_sha256:
            raise ValidationError(_('The stored issued artifact is missing or its checksum changed.'))
        return {'type': 'ir.actions.act_url', 'url': '/web/content/%s?download=true' % self.artifact_id.id, 'target': 'self'}

    def action_new_revision(self, reason=None):
        self.ensure_one(); self.check_access('write'); self.lock_for_update()
        if self.state != 'issued' or not self.env.user.has_group(MANAGER):
            raise AccessError(_('A document manager may prepare a successor to a still-issued version.'))
        text = reason if reason is not None else self.next_revision_note
        if not isinstance(text, str) or not text.strip():
            raise ValidationError(_('Explain why this issued document needs a new version.'))
        if self.sudo().with_context(active_test=False).search_count([('previous_id', '=', self.id)]):
            raise UserError(_('This document already has a successor version.'))
        self._approval_touch_content()
        values = {key: self[key].id or False for key in ('company_id', 'type_id', 'vessel_id', 'voyage_id', 'port_call_id', 'shipment_id', 'partner_id')}
        values.update(name=self.name, revision=self.revision + 1, previous_id=self.id,
            revision_reason=text.strip(), title=self.title, content=self.content, amount=0,
            document_language=self.document_language, approval_voyage_id=self.voyage_id.id or False,
            currency_id=self.company_id.currency_id.id, captured_vessel_ids=[Command.set(self.captured_vessel_ids.ids)])
        context = {key: value for key, value in self.env.context.items() if not key.startswith('default_')}
        successor = super(Document, self.with_context(context)).create(values)
        successor._capture_scope()
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': successor.id, 'view_mode': 'form'}

    def action_cancel(self):
        for record in self:
            record.check_access('write'); record.lock_for_update()
            if not self.env.user.has_group(MANAGER) or not (record.cancellation_note or '').strip():
                raise AccessError(_('A document manager must record the cancellation reason.'))
            record._transition('cancelled', {'draft', 'pending', 'approved', 'rejected', 'issued'})
            super(Document, record).write({'cancelled_at': fields.Datetime.now(), 'cancelled_by_id': self.env.uid})
            record._log_event('document_cancelled', record.cancellation_note)
        return True

    def unlink(self):
        raise AccessError(_('Archive controlled document versions instead of deleting their history.'))
