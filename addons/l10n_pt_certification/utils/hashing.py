import base64
import json

import requests
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from odoo.exceptions import UserError
from odoo.tools import LazyTranslate, float_repr, split_every

_lt = LazyTranslate(__name__)


SIGN_DEFAULT_ENDPOINT = 'https://l10n-pt.api.odoo.com/api/l10n_pt/1'
# The signing service's limit per request.
SIGN_MAX_DOCUMENTS = 1000
ERROR_MESSAGES = {
    "error_connecting_iap": _lt("Unable to connect to the IAP endpoint to sign the documents. Please try later. If the problem persists, please contact Odoo support."),
    "error_db_unknown": _lt("This database is not known by Odoo. Please contact Odoo support."),
    "error_db_no_subscription": _lt("This database does not have a valid subscription. Please contact Odoo support."),
    "error_db_not_production": _lt("This database is not a production database. Please contact Odoo support."),
    "error_db_not_activated": _lt("This database is not activated. Please activate it first."),
    "error_documents_not_provided": _lt("No documents were provided to sign."),
    "error_documents_wrong_format": _lt("The documents provided are not in the correct format. Please contact Odoo support."),
    "error_documents_too_many": _lt("Too many documents were sent to be signed at once. Please contact Odoo support."),
    "error_internal": _lt("The signing service could not sign the documents. Please try later. If the problem persists, please contact Odoo support."),
}


def split_inalterable_hash(inalterable_hash):
    """
    The ``(version, signature)`` of a stored ``$version$signature`` hash: empty when there is none, and the
    signature ``'invalid_hash'``, which matches no message, when it was altered out of that shape.
    """
    if not inalterable_hash:
        return '', ''
    parts = inalterable_hash.split('$')
    if len(parts) != 3 or parts[0]:
        return '', 'invalid_hash'
    return parts[1], parts[2]


def signing_unavailable_error(env, error):
    """
    A ``UserError``, so that every client shows it, flagged with ``l10n_pt_retry_later`` for the callers that
    would otherwise try other documents.

    :param error: ``error_connecting_iap`` or ``error_internal``
    """
    exception = UserError(env._(ERROR_MESSAGES[error]))  # pylint: disable=gettext-variable
    exception.l10n_pt_retry_later = True
    return exception


def call_iap(env, route, params=None):
    """Call ``route`` of the signing service and return its result, or raise a ``UserError``."""
    # sudo: users issuing documents have no access to the system parameters.
    get_param = env['ir.config_parameter'].sudo().get_param
    endpoint = get_param('l10n_pt.iap_endpoint', SIGN_DEFAULT_ENDPOINT)
    params = {**(params or {}), 'db_uuid': get_param('database.uuid')}
    try:
        response = requests.post(f"{endpoint}/{route}", json={"params": params}, timeout=60)
        response.raise_for_status()
        result = response.json().get("result")
    except (
        requests.exceptions.ConnectionError,
        requests.exceptions.Timeout,
        requests.exceptions.HTTPError,
        # Not JSON, e.g. a proxy's error page (requests' own error subclasses it).
        json.JSONDecodeError,
    ) as e:
        raise signing_unavailable_error(env, "error_connecting_iap") from e
    if result is None:
        # A JSON-RPC error: the service failed while handling the request.
        raise signing_unavailable_error(env, "error_internal")
    error = result.get("error")
    if error in ("error_connecting_iap", "error_internal"):
        raise signing_unavailable_error(env, error)
    if error:
        if error in ERROR_MESSAGES:
            raise UserError(env._(ERROR_MESSAGES[error]))  # pylint: disable=gettext-variable
        raise UserError(env._("Unknown error %s while contacting IAP. Please contact Odoo support.", error))
    return result


def format_hash_values(hash_values):
    """
    Render the values a document is signed over as the AT expects them, for signing and verification alike.

    :param hash_values: the ``_l10n_pt_get_hash_values`` of the document
    :return: the components, keyed as the signing service expects them
    """
    return {
        'date': hash_values['date'].strftime('%Y-%m-%d'),
        'system_entry_date': hash_values['system_entry_date'].isoformat(timespec='seconds'),
        'name': hash_values['document_number'],
        'gross_total': float_repr(hash_values['gross_total'], 2),
    }


def get_message_to_hash(hash_values, previous_hash):
    """
    The signed message of a document, rebuilt for verification.

    :param previous_hash: the bare signature of the previous document in the chain
    """
    values = format_hash_values(hash_values)
    return f"{values['date']};{values['system_entry_date']};{values['name']};{values['gross_total']};{previous_hash}"


def sign_records(env, docs_to_sign, model):
    """
    Sign one chain of documents, in requests chained one after the other.

    :return: {record: '$version$signature'}
    """
    res = {}
    docs_to_sign = sorted(docs_to_sign, key=lambda doc: doc['sorting_key'])
    previous_signature = docs_to_sign[0]['previous_signature'] if docs_to_sign else ''
    for chunk in split_every(SIGN_MAX_DOCUMENTS, docs_to_sign):
        result = call_iap(env, "sign_documents", {
            "documents": [{**doc, 'previous_signature': previous_signature} for doc in chunk],
            "model": model,
        })
        if set(result) != {str(doc['id']) for doc in chunk}:
            raise signing_unavailable_error(env, "error_internal")
        for record_id, record_info in result.items():
            res[env[model].browse(int(record_id))] = f"${record_info['signature_version']}${record_info['signature']}"
        previous_signature = result[str(chunk[-1]['id'])]['signature']
    return res


def get_public_keys(env):
    """The public keys of the signing service: {key version: public key}."""
    return {int(version): key for version, key in call_iap(env, "get_public_keys").items()}


def get_public_key(public_keys, inalterable_hash):
    """The key of the version stored in ``inalterable_hash``, or None if it names no known version."""
    version, __ = split_inalterable_hash(inalterable_hash)
    return public_keys.get(int(version)) if version.isdigit() else None


def verify_integrity(message, inalterable_hash, public_key_string):
    """Whether ``inalterable_hash`` holds the signature of ``message`` under the PEM ``public_key_string``."""
    __, signature = split_inalterable_hash(inalterable_hash)
    try:
        public_key = serialization.load_pem_public_key(str.encode(public_key_string))
        public_key.verify(
            base64.b64decode(signature),
            message.encode(),
            padding.PKCS1v15(),
            hashes.SHA1(),
        )
        return True
    except (InvalidSignature, ValueError):  # ValueError: the key or the signature is malformed
        return False
