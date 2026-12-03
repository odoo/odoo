# Part of Odoo. See LICENSE file for full copyright and licensing details.
import requests

from odoo.tools.zeep.exceptions import Error

BAROBILL_URLS = {
    'production': 'https://ws.baroservice.com',
    'staging': 'https://testws.baroservice.com',
}
BAROBILL_NOT_FOUND = -21002
BAROBILL_TIMEOUT = 20


def _get_result_code(result):
    """ Return the Barobill result code of an operation, negative on error and 0 when there is none.

    Operations answer with a number, a string or a list of states. A list only carries a code when
    it holds one state, and a "not found" code there is not an error: the caller reads the state itself.
    """
    if isinstance(result, list):
        code = result[0].BarobillState if len(result) == 1 else 0
        return 0 if code == BAROBILL_NOT_FOUND else code
    if isinstance(result, int):
        return result
    if isinstance(result, str):
        return int(result) if result.startswith('-') and result[1:].isdigit() else 0
    return 0


def call_barobill_api(company, service_name, operation, **kwargs):
    """ Call a Barobill SOAP operation with the credentials of the company.

    :return: a tuple (result, error message)
    """
    company_sudo = company.sudo()
    base_url = BAROBILL_URLS['staging' if company_sudo.l10n_kr_edi_staging_mode else 'production']
    certificate_key = company_sudo.l10n_kr_edi_certificate_key or ''
    try:
        client = company._get_zeep_client__(
            f'{base_url}/{service_name}.asmx?WSDL',
            timeout=BAROBILL_TIMEOUT,
            operation_timeout=BAROBILL_TIMEOUT,
        )
        result = client.service[operation](
            CERTKEY=certificate_key,
            CorpNum=company.partner_id._l10n_kr_edi_get_corp_num(),
            **kwargs,
        )
        code = _get_result_code(result)
        if code < 0:
            message = client.service['GetErrString'](CERTKEY=certificate_key, ErrCode=code)
            if not message or message.lstrip('-').isdigit():
                return result, company.env._("Barobill error %(code)s. Check the Barobill settings.", code=code)
            return result, company.env._("Barobill error %(code)s: %(message)s", code=code, message=message)
    except (Error, requests.exceptions.RequestException) as error:
        return None, company.env._("Could not reach Barobill: %(error)s", error=error)
    return result, None
