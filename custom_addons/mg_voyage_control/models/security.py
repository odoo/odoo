"""Full commercial voyage scope, including legacy approval history and files."""
from hashlib import sha1
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Domain

HISTORY=('mg.voyage.readiness','mg.voyage.close','mg.voyage.budget','mg.voyage.forecast')
CHILDREN=('mg.voyage.leg','mg.voyage.event','mg.voyage.cargo','mg.voyage.noon.report','mg.voyage.port.call')
REPORTS=('mg.voyage.noon.report',)
CONTENT={'name','datas','raw','db_datas','store_fname','checksum','file_size','mimetype','type','url'}


class Users(models.Model):
    _inherit='res.users'
    def _mg_voyage_scope_domain(self,scope,company_ids=None):
        self.ensure_one()
        if not self.has_group('mg_maritime_security.group_vessel_restricted') or self.has_group('mg_maritime_security.group_fleet_wide'):
            return Domain.TRUE
        assets=Domain('vessel_id','in',self.mg_allowed_vessel_ids.ids)
        voyage=(assets & (Domain('fixture_id','=',False)|Domain('fixture_id','any!',self._mg_charter_scope_domain('fixture')))
                & (Domain('estimate_id','=',False)|Domain('estimate_id','any!',self._mg_charter_scope_domain('estimate'))))
        if scope=='voyage':return voyage
        if scope in ('child','wizard'):return Domain('voyage_id','any!',voyage)
        if scope=='correction':return Domain('report_id','any!',Domain('voyage_id','any!',voyage))
        if scope=='history':return assets & Domain('voyage_id','any!',voyage)
        if scope=='planning':
            return (assets & Domain('voyage_id','any!',voyage)
                    & Domain('source_estimate_id','any!',self._mg_charter_scope_domain('estimate')))
        if scope in ('request','decision'):
            # Fixed model/source-ID subquery also protects pre-SP05 history.
            # env.user is sudoed by Odoo. Restore the actual actor explicitly.
            # Keep an immutable ORM-generated SQL subquery in the cached rule,
            # never a Query whose evaluated IDs could become stale after a
            # voyage's commercial scope changes.
            model=self.env['mg.voyage'].with_user(self.id).with_context(
                allowed_company_ids=company_ids or self.company_ids.ids)
            visible=model._search(voyage).subselect() if model.has_access('read') else []
            request=Domain('source_model','!=','mg.voyage')|Domain('source_id','in',visible)
            return request if scope=='request' else Domain('request_id','any!',request)
        raise ValueError('Unknown voyage scope')


class Request(models.Model):
    _inherit='mg.approval.request'
    mg_control_voyage_id=fields.Many2one('mg.voyage',readonly=True,copy=False,ondelete='restrict',check_company=True,index=True)
    @api.model
    def _capture(self,source,values):
        return super()._capture(source,dict(values,mg_control_voyage_id=source.id if source._name=='mg.voyage' else False))
    @api.constrains('mg_control_voyage_id','source_id','source_model')
    def _check_control_source(self):
        for r in self:
            if r.mg_control_voyage_id and (r.source_model!='mg.voyage' or r.source_id!=r.mg_control_voyage_id.id):
                raise ValidationError(_('Voyage approval history must bind to its actual source.'))


class Attachment(models.Model):
    _inherit='ir.attachment'
    @api.model
    def _mg_maritime_models(self):return super()._mg_maritime_models()|frozenset(HISTORY)|{'mg.voyage.port.call'}

    @api.model
    def _mg_report_source(self,model_name,record_id):
        if model_name not in REPORTS or not record_id:return self.env['mg.voyage.noon.report']
        source=self.env[model_name].browse(record_id).exists()
        if not source:raise ValidationError(_('Report evidence requires an existing source.'))
        source.check_access('write');source.voyage_id.check_access('write')
        return source

    def _mg_report_sources(self):
        sources=self.env['mg.voyage.noon.report']
        # Binding IDs only under elevation, never file bytes or source terms.
        for a in self.sudo().with_context(prefetch_fields=False):sources|=self._mg_report_source(a.res_model,a.res_id)
        return sources

    def _mg_check_report_files(self):
        self.check_access('read')
        for a in self:
            if a.type!='binary' or a.url or not a.raw or sha1(a.raw).hexdigest()!=a.checksum:
                raise ValidationError(_('Operational evidence requires stored binary bytes matching its checksum.'))

    def _mg_touch_report_files(self,sources):
        if sources:
            sources.voyage_id._mg_touch_operations()
            if any(r.state=='filed' for r in sources):raise AccessError(_('Filed report evidence is permanent. Attach documents to a correction.'))
            if any(r.voyage_id.state in ('financial_review', 'closed') for r in sources):
                raise AccessError(_('Report evidence cannot change after voyage handover or closure.'))

    @api.model_create_multi
    def create(self,vals_list):
        sources=self.env['mg.voyage.noon.report']
        for vals in vals_list:
            source=self._mg_report_source(vals.get('res_model',self.env.context.get('default_res_model')),
                vals.get('res_id',self.env.context.get('default_res_id')))
            if source:
                if vals.get('type',self.env.context.get('default_type','binary'))!='binary' or vals.get('url',self.env.context.get('default_url')):
                    raise ValidationError(_('Upload stored binary report evidence.'))
                if vals.get('company_id') and vals['company_id']!=source.company_id.id:raise ValidationError(_('Evidence company must match its report.'))
                vals['company_id']=source.company_id.id
            sources|=source
        self._mg_touch_report_files(sources)
        return super().create(vals_list)

    def write(self,vals):
        if CONTENT & vals.keys() or {'res_model','res_id','company_id'} & vals.keys():
            self.check_access('write');self.lock_for_update();sources=self._mg_report_sources()
            for a in self.sudo().with_context(prefetch_fields=False):
                target=self._mg_report_source(vals.get('res_model',a.res_model),vals.get('res_id',a.res_id));sources|=target
                if target:
                    if vals.get('type',a.type)!='binary' or vals.get('url',a.url):raise ValidationError(_('Upload stored binary report evidence.'))
                    if 'company_id' in vals and vals['company_id']!=target.company_id.id:raise ValidationError(_('Evidence company must match its report.'))
            self._mg_touch_report_files(sources)
        return super().write(vals)

    def unlink(self):
        self.check_access('unlink');self.lock_for_update();self._mg_touch_report_files(self._mg_report_sources())
        return super().unlink()


class Report(models.Model):
    _inherit='mg.voyage.noon.report'
    attachment_ids = fields.One2many('ir.attachment', 'res_id',
        domain=[('res_model', '=', 'mg.voyage.noon.report')], string='Report Evidence')

    def _mg_document_payload(self):
        self.ensure_one();self.check_access('read')
        files=self.env['ir.attachment'].search([('res_model','=',self._name),('res_id','=',self.id)]).sorted('id')
        files._mg_check_report_files()
        return [{'id':a.id,'checksum':a.checksum,'res_model':a.res_model,'res_id':a.res_id} for a in files]
    def action_correction(self):
        self.ensure_one();self.check_access('write')
        return {'type':'ir.actions.act_window','res_model':'mg.voyage.report.correction','view_mode':'form',
            'views':[(False,'form')],'target':'new','context':{'default_report_id':self.id}}
