# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging

import requests

from odoo.exceptions import ValidationError
from odoo.tools.urls import urljoin

from odoo.addons.l10n_ph_qrph_maya import const

_logger = logging.getLogger(__name__)


class MayaRequestError(ValidationError):
    """ Maya refused a request, or could not be reached. """


def make_request(env, public_key, endpoint, payload=None, test_mode=False):
    """ Call the Maya Business API.

    :param Environment env: the environment used to translate the errors
    :param str public_key: the publishable key of the Maya account
    :param str endpoint: the path to call, relative to the Maya environment
    :param dict payload: the JSON body to post; the request is a GET when there is none
    :param bool test_mode: whether to call the Maya sandbox instead of production
    :return: the decoded JSON answer
    :rtype: dict
    :raise MayaRequestError: if Maya refuses the request or cannot be reached
    """
    base_url = const.SANDBOX_URL if test_mode else const.PRODUCTION_URL
    try:
        response = requests.request(
            'POST' if payload else 'GET',
            urljoin(base_url, endpoint),
            json=payload,
            auth=(public_key, ''),
            timeout=const.REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        return response.json()
    except requests.exceptions.HTTPError as error:
        # What Maya answers is for the logs: the error is shown to portal customers and kiosk users.
        _logger.warning("Maya refused the request to %s: %s", endpoint, error.response.text)
        raise MayaRequestError(env._(
            "Maya refused the QRPH request (HTTP %s).", error.response.status_code,
        ))
    except (requests.exceptions.RequestException, ValueError):
        raise MayaRequestError(env._("Could not establish a connection to the Maya API."))
