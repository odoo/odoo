# Part of Odoo. See LICENSE file for full copyright and licensing details.

import requests
from stdnum.th import tin

from odoo.tools.urls import urljoin

INET_URLS = {
    'staging': 'https://uatservice-etax.one.th',
    'production': 'https://service-etax.one.th',
}
# Identifies Odoo to INET, the same for every database: not a secret.
INET_PARTNER_ID = 'qgMNedxPQYqxG1k0BYSbZVtlaY9kt6gYwA3C6TZJ8Ht1GyC9hEXZstmACBSMMuWizSGg87otWRnuDhkxGgXFr93otChcm8pMETvBu90EerFVcZsr6rb8qZ87GC0HIgOYtqsNaObF5R1HuwQazYx7kZdJGaL8oCCknSae5eS05guUF4LzsMuPAFKVRY7kKz2D7EPtwlFyATFlXJCqmIuow1WfbMoGeDAxPTMKBr5dV3x3IzNfY7zK2Mg6btvzi0YhqWGc1Gwn2urda9mzwNtPcq8ciYUXljhk8NeE1jYKukGTU0KdBG6vTotAa6zKwq6lMJZ1CyPjrNXM3Sek9u4TBxvDUv5uDiwqu104ypkNcz4j4ZaB1MUGbEpVI6SQDa2EJ1FTmW5lZx4TpfHwLwF2DfT3XpkrnLu2GOFCIvnBkddAKmnD2pPJ4894r5h7uwb8dmGedsBvWPmnTsPFi7LmkAuqiEe9i5jvNeIaB72XuWp4m9SURtQTMpWZy5LxOIXBxHIGLX1fcDc2rapanY'
INET_TIMEOUT = 60


def call_inet_api(company, endpoint, data, files=None, as_json=False):
    """ Post a request to INET: multipart with the seller and Odoo added, or `data` alone as JSON.

    :return: (response_dict, error_message)
    """
    company = company.sudo()
    environment = 'staging' if company.l10n_th_edi_inet_staging_mode else 'production'
    url = urljoin(INET_URLS[environment], endpoint)
    if as_json:
        body = {'json': data}
    else:
        form_data = {
            'SellerTaxId': tin.compact(company.vat or ''),
            'SellerBranchId': company._l10n_th_edi_get_branch_code(),
            'SourceSystem': 'Odoo',
            **({'PartnerID': INET_PARTNER_ID} if environment == 'production' else {}),
            **data,
        }
        # Sending every field as a file part forces a multipart body, which is what INET expects.
        body = {'files': {key: (None, value) for key, value in form_data.items()} | (files or {})}
    try:
        response = requests.post(
            url,
            **body,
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
