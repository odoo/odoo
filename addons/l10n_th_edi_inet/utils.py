# Part of Odoo. See LICENSE file for full copyright and licensing details.

import requests
from stdnum.th import tin

from odoo.tools.urls import urljoin

INET_URLS = {
    'staging': 'https://uatservice-etax.one.th',
    'production': 'https://service-etax.one.th',
}
INET_TIMEOUT = 60


def call_inet_api(company, endpoint, data, files=None):
    """ Post a multipart request to INET.

    :return: (response_dict, error_message)
    """
    company = company.sudo()
    url = urljoin(INET_URLS['staging' if company.l10n_th_edi_inet_staging_mode else 'production'], endpoint)
    form_data = {
        'SellerTaxId': tin.compact(company.vat or ''),
        'SellerBranchId': company._l10n_th_edi_get_branch_code(),
        'SourceSystem': 'Odoo',
        **({'APIKey': company.l10n_th_edi_inet_api_key} if company.l10n_th_edi_inet_api_key else {}),
        **data,
    }
    try:
        response = requests.post(
            url,
            # Sending every field as a file part forces a multipart body, which is what INET expects.
            files={key: (None, value) for key, value in form_data.items()} | (files or {}),
            headers={'Authorization': company.l10n_th_edi_inet_authorization_code},
            timeout=INET_TIMEOUT,
        )
        response.raise_for_status()
        return response.json(), None
    except (requests.RequestException, ValueError) as error:
        return {}, company.env._("Could not reach INET: %s", error)


def download_inet_file(env, url):
    """ Download a file from a link returned by INET. The links expire after 5 minutes.

    :return: (file_content, error_message)
    """
    try:
        response = requests.get(url, timeout=INET_TIMEOUT)
        response.raise_for_status()
        return response.content, None
    except requests.RequestException as error:
        return None, env._("Could not download the signed file from INET: %s", error)
