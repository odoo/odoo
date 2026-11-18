from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import LockError, UserError

from odoo.addons.l10n_pt_at_webservice.const import (
    PT_AT_DOCUMENT_TYPE_MAPPING,
    PT_AT_MEIO_PROCESSAMENTO,
)
from odoo.addons.l10n_pt_certification.const import PT_CERTIFICATION_NUMBER

# The AT's refusal to register a series it already holds.
PT_AT_SERIES_ALREADY_REGISTERED = 4001


class L10nPtATSeries(models.Model):
    _inherit = "l10n_pt.at.series"

    l10n_pt_at_ws_offline = fields.Boolean(compute='_compute_l10n_pt_at_ws_offline')
    l10n_pt_at_ws_registration_date = fields.Date(
        string="Registered with the AT on",
        readonly=True,
        copy=False,
        help="The day the AT registered the series through the webservice; empty when its code was entered by hand.",
    )
    l10n_pt_at_ws_annulment_date = fields.Date(
        string="Annulled at the AT on",
        readonly=True,
        copy=False,
    )
    l10n_pt_at_ws_can_annul = fields.Boolean(compute='_compute_l10n_pt_at_ws_can_annul')
    l10n_pt_at_ws_finalization_date = fields.Date(
        string="Finalised at the AT on",
        readonly=True,
        copy=False,
    )
    l10n_pt_at_ws_can_finalize = fields.Boolean(compute='_compute_l10n_pt_at_ws_can_finalize')
    l10n_pt_at_ws_error = fields.Char(
        string="Registration Error",
        readonly=True,
        copy=False,
        help="Why the series could not be registered with the AT when it was created.",
    )

    @api.depends('company_id')
    def _compute_l10n_pt_at_ws_offline(self):
        for company, series in self.grouped('company_id').items():
            series.l10n_pt_at_ws_offline = not company or not company._l10n_pt_at_ws_environment('series')

    @api.depends('at_code', 'l10n_pt_at_ws_registration_date', 'l10n_pt_at_ws_annulment_date', 'l10n_pt_at_ws_offline')
    def _compute_l10n_pt_at_ws_can_annul(self):
        # The AT annuls only unused series, on the day it registered them or the next. Today's date and the
        # series' documents also decide it, but cannot be declared as dependencies.
        earliest = self._l10n_pt_at_ws_today() - timedelta(days=1)
        candidates = self.filtered(lambda s: (
            s._origin
            and s.at_code
            and s.l10n_pt_at_ws_registration_date
            and s.l10n_pt_at_ws_registration_date >= earliest
            and not s.l10n_pt_at_ws_annulment_date
            and not s.l10n_pt_at_ws_offline
        ))
        used = candidates._origin._l10n_pt_get_used()
        for series in self:
            series.l10n_pt_at_ws_can_annul = series in candidates and series._origin not in used

    @api.depends('at_code', 'date_end', 'l10n_pt_at_ws_finalization_date', 'l10n_pt_at_ws_annulment_date', 'l10n_pt_at_ws_offline')
    def _compute_l10n_pt_at_ws_can_finalize(self):
        # No document may be issued in a finalised series, so every numbered one must be issued already: an
        # invoice posted on the series' last day may be issued later.
        today = self._l10n_pt_at_ws_today()
        candidates = self.filtered(lambda s: (
            s._origin
            and s.at_code
            and s.date_end and s.date_end < today
            and not s.l10n_pt_at_ws_finalization_date
            and not s.l10n_pt_at_ws_annulment_date
            and not s.l10n_pt_at_ws_offline
        ))._origin
        not_issued = self.browse()
        for model_name in self._l10n_pt_document_models():
            # sudo: a series shared across branches holds documents of companies the user may not see.
            documents = self.env[model_name].sudo()
            not_issued |= documents.search_fetch(
                [('l10n_pt_at_series_id', 'in', candidates.ids), ('l10n_pt_issued_on', '=', False), *documents._l10n_pt_numbered_domain()],
                ['l10n_pt_at_series_id'],
            ).l10n_pt_at_series_id
        finalizable = candidates._l10n_pt_get_used() - not_issued
        for series in self:
            series.l10n_pt_at_ws_can_finalize = series._origin in finalizable

    def write(self, vals):
        if 'date_end' in vals and self.filtered('l10n_pt_at_ws_finalization_date'):
            raise UserError(self.env._("The end of a series finalised at the AT cannot be changed."))
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for record in records:
            if record.at_code or record.l10n_pt_at_ws_offline:
                continue
            # The series is kept even if the AT refuses it: it can be registered later, or its code entered by hand.
            try:
                with self.env.cr.savepoint():
                    record.action_l10n_pt_at_ws_register()
            except UserError as e:
                error = e.args[0]
                record.l10n_pt_at_ws_error = error
                self.env.user._bus_send('simple_notification', {
                    'type': 'warning',
                    'sticky': True,
                    'title': self.env._("AT series %(series)s saved without validation code", series=record.document_identifier),
                    'message': self.env._(
                        "%(error)s — Register it again from the series, or enter the code obtained from the Portal das Finanças.",
                        error=error,
                    ),
                })
        return records

    def _l10n_pt_at_ws_today(self):
        """Today in Lisbon, the AT's day."""
        return fields.Date.context_today(self.with_context(tz='Europe/Lisbon'))

    def _l10n_pt_at_ws_last_issued_number(self):
        """The number, in the series, of its last issued document."""
        self.ensure_one()
        numbers = [0]
        for model_name in self._l10n_pt_document_models():
            # sudo: a series shared across branches holds documents of companies the user may not see.
            documents = self.env[model_name].sudo().search_fetch(
                [('l10n_pt_at_series_id', '=', self.id), ('l10n_pt_issued_on', '!=', False)],
                ['l10n_pt_document_number'],
            )
            numbers += [document._l10n_pt_get_sequence_number() for document in documents]
        return max(numbers)

    def _l10n_pt_at_ws_lock(self):
        """Check access, lock and re-read the series before a call to the AT, which cannot be undone."""
        self.ensure_one()
        self.check_access('write')
        try:
            self.lock_for_update()
        except LockError:
            raise UserError(self.env._(
                "The series %(series)s is being changed right now. Please try again in a moment.",
                series=self.document_identifier,
            )) from None
        self.invalidate_recordset()

    def _l10n_pt_at_ws_series_key(self):
        """The series as the AT identifies it: its name, document class and document type."""
        self.ensure_one()
        mapping = PT_AT_DOCUMENT_TYPE_MAPPING.get(self.document_type)
        if not mapping:
            raise UserError(self.env._(
                "Series of type %(type)s cannot be registered with the AT webservice.",
                type=self.document_type_name or self.document_type,
            ))
        return {'serie': self.name, **mapping}

    def _l10n_pt_at_ws_get_registration_params(self):
        self.ensure_one()
        # The AT refuses an expected start before its today, and treats it as indicative only: documents may
        # be issued before it.
        return {
            **self._l10n_pt_at_ws_series_key(),
            'tipoSerie': 'F' if self.training_series else 'N',
            'numInicialSeq': 1,
            'dataInicioPrevUtiliz': max(self.date_start, self._l10n_pt_at_ws_today()),
            'numCertSWFatur': int(PT_CERTIFICATION_NUMBER),
            'meioProcessamento': PT_AT_MEIO_PROCESSAMENTO,
        }

    def action_l10n_pt_at_ws_register(self):
        """Register the series with the AT (registarSerie) and store its validation code."""
        self._l10n_pt_at_ws_lock()
        environment = self.company_id._l10n_pt_at_ws_environment('series')
        if not environment:
            # sudo (company name): a branch user may not read the root company a series belongs to.
            raise UserError(self.env._(
                "The AT webservice is offline for company %(company)s: enter the validation code obtained "
                "from the Portal das Finanças, or add an AT webservice account for series in the Accounting Settings.",
                company=self.company_id.sudo().name,
            ))
        if self.l10n_pt_at_ws_annulment_date:
            raise UserError(self.env._(
                "The series %(series)s was annulled at the AT: its name can never be registered again for this document type.",
                series=self.document_identifier,
            ))
        if self.at_code:
            return  # registered meanwhile

        if environment == 'test' and not self.training_series:
            self.training_series = True
        params = self._l10n_pt_at_ws_get_registration_params()
        answer = self.company_id._l10n_pt_at_ws_call('series', 'register', params, accept=(PT_AT_SERIES_ALREADY_REGISTERED,))
        if answer['codResultOper'] == PT_AT_SERIES_ALREADY_REGISTERED:
            info_serie = self._l10n_pt_at_ws_find_registered_series(params)
            if not info_serie:
                raise self.env['l10n_pt.at.ws.account']._l10n_pt_at_ws_refusal('series', answer)
            self._l10n_pt_at_ws_check_code_unused(info_serie['codValidacaoSerie'])
        else:
            info_serie = (answer['infoSerie'] or [{}])[0]
            if not info_serie.get('codValidacaoSerie'):
                raise UserError(self.env._("The AT registered the series but no validation code was returned."))
        self.write({
            'at_code': info_serie['codValidacaoSerie'],
            'l10n_pt_at_ws_registration_date': info_serie.get('dataRegisto') or self._l10n_pt_at_ws_today(),
            'l10n_pt_at_ws_error': False,
        })

    def _l10n_pt_at_ws_find_registered_series(self, params):
        """
        The series (``infoSerie``) the AT already holds for these registration parameters, or False.

        A registration survives a rollback of our transaction, so its code is read back. Only an active
        series of this certified program is taken: one registered by another program is numbered there.
        """
        try:
            answer = self.company_id._l10n_pt_at_ws_call(
                'series', 'query', {key: params[key] for key in ('serie', 'classeDoc', 'tipoDoc')},
            )
        except UserError:
            return False
        return next((
            info_serie for info_serie in answer['infoSerie']
            if info_serie.get('estado') == 'A'
            and info_serie.get('tipoSerie') == params['tipoSerie']
            and (info_serie.get('serie') or '').upper() == params['serie'].upper()
            and info_serie.get('numCertSWFatur') == params['numCertSWFatur']  # both int: xsd:integer in the WSDL
            and info_serie.get('meioProcessamento') == params['meioProcessamento']
            and info_serie.get('codValidacaoSerie')
        ), False)

    def _l10n_pt_at_ws_check_code_unused(self, at_code):
        """Refuse ``at_code`` when another series holds it, whatever its company."""
        self.ensure_one()
        # sudo: the series holding the code may belong to another company of the same NIF
        holder = self.sudo().with_context(active_test=False).search([('at_code', '=', at_code), ('id', '!=', self.id)], limit=1)
        if holder:
            raise UserError(self.env._(
                "The AT has already registered a series %(name)s of this document type, whose code %(code)s is "
                "that of the series %(series)s of company %(company)s. Series are registered once per tax number: "
                "use that series, or give this one another name.",
                name=self.name, code=at_code, series=holder.document_identifier, company=holder.company_id.name,
            ))

    def _l10n_pt_at_ws_success_notification(self, message):
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': message,
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }

    def action_l10n_pt_at_ws_annul(self):
        """
        Annul at the AT a series registered by mistake (anularSerie). The AT never accepts its name again for
        this document type, so the series is kept, ended and without code.
        """
        self._l10n_pt_at_ws_lock()
        if not self.l10n_pt_at_ws_can_annul:
            raise UserError(self.env._(
                "The series %(series)s cannot be annulled: the AT annuls only a series it registered through "
                "the webservice today or yesterday, in which no document was numbered.",
                series=self.document_identifier,
            ))
        self.company_id._l10n_pt_at_ws_call('series', 'annul', {
            **self._l10n_pt_at_ws_series_key(),
            'codValidacaoSerie': self.at_code,
            'motivo': 'ER',  # Anulação por erro de registo
            'declaracaoNaoEmissao': True,  # no document was issued in the series
        })
        today = self._l10n_pt_at_ws_today()
        self.write({
            'at_code': False,
            'date_end': today - timedelta(days=1),
            'l10n_pt_at_ws_annulment_date': today,
            'l10n_pt_at_ws_error': False,
        })
        return self._l10n_pt_at_ws_success_notification(self.env._(
            "The series %(series)s was annulled at the AT. It is kept, ended, so that its name is not used again.",
            series=self.document_identifier,
        ))

    def action_l10n_pt_at_ws_finalize(self):
        """Finalise an ended series at the AT (finalizarSerie): no document may be issued in it afterwards."""
        self._l10n_pt_at_ws_lock()
        if not self.l10n_pt_at_ws_can_finalize:
            raise UserError(self.env._(
                "The series %(series)s cannot be finalised: only a series with an AT code, ended, with issued "
                "documents and none numbered but not issued yet, can be.",
                series=self.document_identifier,
            ))
        last_issued = self._l10n_pt_at_ws_last_issued_number()
        self.company_id._l10n_pt_at_ws_call('series', 'finalize', {
            **self._l10n_pt_at_ws_series_key(),
            'codValidacaoSerie': self.at_code,
            'seqUltimoDocEmitido': last_issued,
        })
        self.l10n_pt_at_ws_finalization_date = self._l10n_pt_at_ws_today()
        return self._l10n_pt_at_ws_success_notification(self.env._(
            "The series %(series)s was finalised at the AT, its last document being number %(number)s.",
            series=self.document_identifier, number=last_issued,
        ))
