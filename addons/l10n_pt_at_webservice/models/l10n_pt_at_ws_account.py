from datetime import date

import requests

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import LazyTranslate, format_datetime

from odoo.addons.l10n_pt_at_webservice.utils import ws_security
from odoo.addons.l10n_pt_certification.utils.hashing import (
    ERROR_MESSAGES,
    SIGN_DEFAULT_ENDPOINT,
)

_lt = LazyTranslate(__name__)

# Twice the 30 seconds Odoo's proxy waits for the AT, so that its own timeout error is received.
PT_AT_WS_PROXY_TIMEOUT = 60

# Why the AT gave no answer, by the `error` of `_l10n_pt_at_ws_request`.
PT_AT_WS_ERROR_MESSAGES = {
    'error_no_account': _lt(
        "Company %(company)s has no AT webservice account for %(service)s. Add one in the Accounting Settings, "
        "or enter the codes obtained from the Portal das Finanças.",
    ),
    'error_public_key_expired': _lt(
        "The AT public key certificate shipped with Odoo expired on %(date)s. "
        "Contact Odoo support to get the certificate the AT currently uses.",
    ),
    'error_proxy_timeout': _lt("The AT webservice did not answer in time: %(error)s. Please try again later."),
    'error_proxy_unreachable': _lt("Could not connect to Odoo's AT webservice service: %(error)s. Please try again later."),
    'error_at_fault': _lt("The AT webservice refused the request: %(error)s"),
    'error_at_http': _lt("The AT webservice answered with an HTTP error (%(status)s)."),
    'error_at_timeout': _lt("The AT webservice did not answer in time. Please try again later."),
    'error_at_unreachable': _lt("Could not connect to the AT webservice. Please try again later."),
    'error_at_tls': _lt("The secure connection to the AT webservice failed. Please contact Odoo support."),
    'error_at_no_certificate': _lt("Odoo's connection to this AT webservice environment is not set up. Please contact Odoo support."),
    'error_at_unreadable': _lt("The answer of the AT webservice could not be read. Please try again later."),
    'error_params_wrong_format': _lt("The request to the AT webservice was not in the expected form. Please contact Odoo support."),
    'error_internal': _lt(
        "Odoo's AT webservice service could not handle the request. Please try again later. "
        "If the problem persists, please contact Odoo support.",
    ),
}


class L10nPtAtWsAccount(models.Model):
    _name = 'l10n_pt.at.ws.account'
    _description = "AT Webservice Account"
    _rec_name = 'username'
    _order = 'company_id, id'

    def _default_company_id(self):
        root = self.env.company.root_id
        return root if root.account_fiscal_country_id.code == 'PT' else False

    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        comodel_name='res.company',
        required=True,
        ondelete='cascade',
        default=_default_company_id,
        domain=[('parent_id', '=', False), ('account_fiscal_country_id.code', '=', 'PT')],
        help="The company whose tax number the sub-user belongs to. Its branches, which share its tax number, "
             "use its accounts.",
    )
    username = fields.Char(
        required=True,
        help="The sub-user of the Portal das Finanças, as <tax number>/<sub-user number>, e.g. 599999993/37.",
    )
    password = fields.Char(required=True, groups='base.group_system')
    environment = fields.Selection(
        selection=[
            ('test', "Test"),
            ('prod', "Production"),
        ],
        required=True,
        default='test',
        help="Where the calls go: the AT's test server, whose registrations are not official, or its production "
             "server. Both check the sub-user's real Portal das Finanças password.",
    )
    service_ids = fields.Many2many(
        comodel_name='l10n_pt.at.ws.service',
        string="Webservices",
        required=True,
        help="The AT webservices this account is used for. A webservice without an account is offline: its "
             "codes are entered by hand.",
    )
    at_profiles = fields.Char(
        string="Required AT Profiles",
        compute='_compute_at_profiles',
        help="The profiles the sub-user needs on the Portal das Finanças for the webservices of this account.",
    )

    @api.depends('service_ids.at_profile')
    def _compute_at_profiles(self):
        for account in self:
            account.at_profiles = ", ".join(sorted(set(account.service_ids.mapped('at_profile'))))

    @api.constrains('company_id')
    def _check_company_is_root(self):
        if branch_account := self.filtered(lambda a: a.company_id.parent_id):
            raise ValidationError(self.env._(
                "An AT webservice account belongs to the company holding the tax number, not to its branch %(branch)s.",
                branch=branch_account[0].company_id.name,
            ))

    @api.constrains('active', 'company_id', 'service_ids')
    def _check_one_account_per_service(self):
        others = self.search([
            ('company_id', 'in', self.company_id.ids),
            ('service_ids', 'in', self.service_ids.ids),
        ])
        for account in self.filtered('active'):
            for other in others - account:
                if other.company_id == account.company_id and (shared := other.service_ids & account.service_ids):
                    raise ValidationError(self.env._(
                        "Company %(company)s already has an active AT webservice account for %(services)s: %(account)s. "
                        "Archive it first, or remove these webservices from it.",
                        company=account.company_id.name,
                        services=shared.mapped('name'),
                        account=other.username,
                    ))

    @api.model
    def _l10n_pt_at_ws_find(self, company, service_code):
        """The active account for ``service_code`` of ``company``, or of the root company of its tax number."""
        return self.search([
            ('company_id', 'parent_of', company.id),
            ('service_ids.code', '=', service_code),
        ], limit=1)

    @api.model
    def _l10n_pt_at_ws_operations(self):
        """
        The operations callable through Odoo's IAP proxy, at ``/<service_code>/<operation>``; each webservice
        module adds its own.

        :return: ``{(service_code, operation): success_codes}``, the AT's result codes that mean success
        """
        return {
            ('series', 'register'): (2001,),  # registarSerie
            ('series', 'query'): (2002, 4048),  # consultarSeries; 4048: no series found
            ('series', 'annul'): (2003,),  # anularSerie
            ('series', 'finalize'): (2004,),  # finalizarSerie
        }

    def _l10n_pt_at_ws_request(self, service_code, operation, params):
        """
        Call an AT webservice operation with this account, through Odoo's IAP proxy, which presents Odoo's
        client certificate to the AT. Failures are returned, not raised: a caller handling many documents
        decides for each.

        :param params: the operation's parameters, as named in the AT's WSDL
        :return: the AT's answer, whatever its result, or ``{'error': code, ...}`` when there is none
        """
        self.ensure_one()
        if (service_code, operation) not in self._l10n_pt_at_ws_operations():
            raise ValueError(f"Unknown AT webservice operation {service_code!r} / {operation!r}")
        public_cert_end = ws_security.get_at_certificate_expiry()
        if public_cert_end < fields.Datetime.now():
            return {'error': 'error_public_key_expired', 'date': format_datetime(self.env, public_cert_end)}
        ICP = self.env['ir.config_parameter'].sudo()
        endpoint = ICP.get_param('l10n_pt.iap_endpoint', SIGN_DEFAULT_ENDPOINT)
        payload = {
            'db_uuid': ICP.get_param('database.uuid'),
            'environment': self.environment,
            'token': ws_security.seal_username_token(self.username, self.password),
            'params': {key: value.isoformat() if isinstance(value, date) else value for key, value in params.items()},
        }
        try:
            response = requests.post(f"{endpoint}/{service_code}/{operation}", json={'params': payload}, timeout=PT_AT_WS_PROXY_TIMEOUT)
            response.raise_for_status()
            answer = response.json().get('result')
        except requests.exceptions.Timeout as e:
            return {'error': 'error_proxy_timeout', 'message': str(e)}
        except (requests.exceptions.RequestException, ValueError) as e:
            return {'error': 'error_proxy_unreachable', 'message': str(e)}
        if not isinstance(answer, dict):
            # A JSON-RPC error: the proxy failed while handling the request.
            return {'error': 'error_internal'}
        return answer

    def _l10n_pt_at_ws_call(self, service_code, operation, params, accept=()):
        """Same as ``_l10n_pt_at_ws_request``, but raise on failure: see ``_l10n_pt_at_ws_check_answer``."""
        answer = self._l10n_pt_at_ws_request(service_code, operation, params)
        return self._l10n_pt_at_ws_check_answer(service_code, operation, answer, accept=accept)

    @api.model
    def _l10n_pt_at_ws_check_answer(self, service_code, operation, answer, accept=()):
        """
        Return ``answer`` if the operation succeeded, else raise a UserError.

        :param accept: the AT's refusal codes the caller handles: returned, not raised
        """
        if 'error' in answer:
            raise UserError(self._l10n_pt_at_ws_error_message(answer))
        code, _message = self._l10n_pt_at_ws_answer_status(service_code, answer)
        if code not in (*self._l10n_pt_at_ws_operations()[service_code, operation], *accept):
            raise self._l10n_pt_at_ws_refusal(service_code, answer)
        return answer

    @api.model
    def _l10n_pt_at_ws_answer_status(self, service_code, answer):
        """The AT's ``(code, message)`` in ``answer``: each webservice names them differently."""
        if service_code == 'series':
            return answer['codResultOper'], answer['msgResultOper']
        raise NotImplementedError(f"No answer status for AT webservice {service_code!r}")

    @api.model
    def _l10n_pt_at_ws_refusal(self, service_code, answer):
        code, message = self._l10n_pt_at_ws_answer_status(service_code, answer)
        return UserError(self.env._("The AT refused the request (%(code)s): %(message)s", code=code, message=message or ''))

    @api.model
    def _l10n_pt_at_ws_error_message(self, answer):
        """The user's message for an ``error`` of ``_l10n_pt_at_ws_request``."""
        error = answer['error']
        if error.startswith('error_db_') and error in ERROR_MESSAGES:
            return self.env._(ERROR_MESSAGES[error])  # pylint: disable=gettext-variable
        if error == 'error_params_wrong_format' and answer.get('message'):
            # The proxy's check of the request against the AT's WSDL names the field.
            return self.env._("The request to the AT webservice was not in the expected form: %(error)s", error=answer['message'])
        if error == 'error_at_http' and answer.get('status') in (401, 403):
            return self.env._("The AT webservice refused the connection (HTTP %(status)s). Please contact Odoo support.", status=answer['status'])
        message = PT_AT_WS_ERROR_MESSAGES.get(error, PT_AT_WS_ERROR_MESSAGES['error_internal'])
        # A lazy translation takes no arguments: its placeholders are filled once translated.
        return self.env._(message) % {  # pylint: disable=gettext-variable
            'company': answer.get('company'),
            'service': answer.get('service'),
            'date': answer.get('date'),
            'status': answer.get('status'),
            'error': answer.get('message') or '',
        }

    def action_l10n_pt_at_ws_test_connection(self):
        """Check the account with each of its webservices, by calls that change nothing at the AT."""
        self.ensure_one()
        results = [self._l10n_pt_at_ws_test_service(service) for service in self.service_ids]
        all_checked = all(checked for checked, _message in results)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success' if all_checked else 'warning',
                'sticky': not all_checked,
                'title': self.env._("AT webservice account %(username)s", username=self.username),
                'message': " ".join(message for _checked, message in results),
            },
        }

    def _l10n_pt_at_ws_test_service(self, service):
        """
        Check this account with ``service`` by a call that changes nothing at the AT; each webservice module
        adds its own.

        :return: ``(checked, message)``
        """
        self.ensure_one()
        if service.code == 'series':
            # A query only reads.
            self._l10n_pt_at_ws_call('series', 'query', {'dataRegistoDe': self.env['l10n_pt.at.series']._l10n_pt_at_ws_today()})
            return True, self.env._(
                "%(service)s: the AT's %(environment)s webservice accepted the credentials.",
                service=service.name,
                environment=dict(self._fields['environment']._description_selection(self.env))[self.environment],
            )
        return False, self.env._(
            "%(service)s: cannot be checked without sending a document; the sub-user needs the %(profile)s profile.",
            service=service.name, profile=service.at_profile,
        )
