# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Embed RFC 3161 document timestamps in PDF files.

The issuer of a token (the Odoo IAP service) verifies its signature,
certificate chain and revocation status. These helpers bind the token to the
PDF revision it was requested for, embed it and check the result.
"""

from datetime import UTC, datetime, timedelta
import io

from asn1crypto import cms, core, tsp
from cryptography.hazmat.primitives import hashes

from odoo.tools.pdf import PdfFileReader, PdfReadError
from odoo.tools.pdf.signature import PdfSigner, PreparedSignature

MAX_TIMESTAMP_TOKEN_BYTES = 1024 * 1024
CLOCK_TOLERANCE = timedelta(minutes=5)


def _sha256(data):
    digest = hashes.Hash(hashes.SHA256())
    digest.update(data)
    return digest.finalize()


def _signer_certificate(signed_data):
    sid = signed_data['signer_infos'][0]['sid']
    if isinstance(signed_data['certificates'], core.Void):
        return None
    for choice in signed_data['certificates']:
        if choice.name != 'certificate':
            continue
        certificate = choice.chosen
        if sid.name == 'issuer_and_serial_number':
            if (certificate.issuer == sid.chosen['issuer']
                    and certificate.serial_number == sid.chosen['serial_number'].native):
                return certificate
        elif certificate.key_identifier == sid.chosen.native:
            return certificate
    return None


def check_timestamp_token(token_der, digest, nonce, *, not_before=None):
    """Check that an RFC 3161 token timestamps ``digest`` for the request ``nonce``.

    Besides the binding, return what the authority states about the
    timestamp, which an auditor may need to quote to it. The signer
    certificate is the one the token's signer identifier designates; it is
    not verified here.

    :return: a dict with ``generated_at`` (aware UTC datetime), ``policy_oid``,
        ``serial_number`` (int), ``hash_algorithm``, ``accuracy`` (timedelta
        or None), ``tsa_name`` (str or None) and ``certificate`` (None, or a
        dict with ``subject``, ``common_name``, ``issuer``, ``serial_number``,
        ``valid_from`` and ``valid_until`` of the signer certificate)
    :raise ValueError: when the token is malformed or does not match the request
    """
    if not isinstance(token_der, bytes) or not token_der or len(token_der) > MAX_TIMESTAMP_TOKEN_BYTES:
        raise ValueError('The timestamp token is missing or exceeds the size limit')
    try:
        token = cms.ContentInfo.load(token_der, strict=True)
        if token['content_type'].native != 'signed_data':
            raise ValueError('Expected a signed timestamp token')
        signed_data = token['content']
        encapsulated = signed_data['encap_content_info']
        if len(signed_data['signer_infos']) != 1 or encapsulated['content_type'].native != 'tst_info':
            raise ValueError('Expected one timestamp signer and timestamp information')
        info = tsp.TSTInfo.load(encapsulated['content'].contents)
        imprint = info['message_imprint']
        if (info['version'].native != 'v1' or imprint['hash_algorithm']['algorithm'].native != 'sha256'
                or imprint['hashed_message'].native != digest or info['nonce'].native != nonce):
            raise ValueError('The timestamp does not match the requested digest or nonce')
        generated = info['gen_time'].native
        details = {
            'generated_at': generated,
            'policy_oid': info['policy'].native,
            'serial_number': info['serial_number'].native,
            'hash_algorithm': imprint['hash_algorithm']['algorithm'].native,
            'accuracy': None,
            'tsa_name': None,
            'certificate': None,
        }
        if not isinstance(info['accuracy'], core.Void):
            accuracy = info['accuracy'].native
            details['accuracy'] = timedelta(
                seconds=accuracy['seconds'] or 0,
                milliseconds=accuracy['millis'] or 0,
                microseconds=accuracy['micros'] or 0,
            )
        tsa = info['tsa']
        if not isinstance(tsa, core.Void):
            details['tsa_name'] = tsa.chosen.human_friendly if tsa.name == 'directory_name' else str(tsa.native)
        if certificate := _signer_certificate(signed_data):
            details['certificate'] = {
                'subject': certificate.subject.human_friendly,
                'common_name': certificate.subject.native.get('common_name'),
                'issuer': certificate.issuer.human_friendly,
                'serial_number': certificate.serial_number,
                'valid_from': certificate.not_valid_before,
                'valid_until': certificate.not_valid_after,
            }
    except (KeyError, TypeError, IndexError) as error:
        raise ValueError('Unreadable timestamp token') from error
    if generated > datetime.now(UTC) + CLOCK_TOLERANCE or (not_before and generated < not_before - CLOCK_TOLERANCE):
        raise ValueError('The timestamp time is outside the issuance interval')
    return details


def _timestamp_revision(pdf_data):
    try:
        return _read_timestamp_revision(pdf_data)
    except (PdfReadError, KeyError, TypeError, AttributeError, UnicodeError) as error:
        raise ValueError('Unreadable document timestamp revision') from error


def _read_timestamp_revision(pdf_data):
    # Scanner PDFs often have slightly broken cross-references, which the signer
    # also tolerates. The checks below rest on the byte range and digest instead.
    reader = PdfFileReader(io.BytesIO(pdf_data), strict=False)
    fields = reader.get_fields() or {}
    for field in reversed(list(fields.values())):
        value = field.get('/V')
        if not value:
            continue
        signature = value.get_object()
        if signature.get('/Type') != '/DocTimeStamp' or signature.get('/SubFilter') != '/ETSI.RFC3161':
            continue
        ranges = list(signature['/ByteRange'])
        if (len(ranges) != 4 or any(not isinstance(value, int) for value in ranges)
                or ranges[0] != 0 or not 0 < ranges[1] < ranges[2] <= len(pdf_data)
                or ranges[3] < 0 or ranges[2] + ranges[3] != len(pdf_data)
                or pdf_data[ranges[1]:ranges[1] + 1] != b'<' or pdf_data[ranges[2] - 1:ranges[2]] != b'>'):
            raise ValueError('The document timestamp must cover the entire final PDF revision')
        if ranges[2] - ranges[1] - 2 > 2 * MAX_TIMESTAMP_TOKEN_BYTES:
            raise ValueError('The embedded timestamp exceeds the size limit')
        digest = _sha256(pdf_data[:ranges[1]] + pdf_data[ranges[2]:])
        contents = bytes.fromhex(pdf_data[ranges[1] + 1:ranges[2] - 1].decode('ascii'))
        # pypdf 5 reads the zero-filled placeholder as a text string: compare raw bytes.
        if contents != signature['/Contents'].original_bytes:
            raise ValueError('The PDF timestamp contents do not match its byte range')
        return PreparedSignature(bytearray(pdf_data), digest, ranges[1] + 1, ranges[2] - 1), contents
    raise ValueError('No document timestamp was found')


def check_document_timestamp(pdf_data, digest, nonce, *, not_before=None):
    """Check that the document timestamp of ``pdf_data`` covers the whole file
    and timestamps ``digest`` for the request ``nonce``.

    :return: see :func:`check_timestamp_token`
    :raise ValueError: when the PDF or its token does not match
    """
    prepared, contents = _timestamp_revision(pdf_data)
    if prepared.digest != digest:
        raise ValueError('The timestamped PDF does not match its prepared revision')
    token = cms.ContentInfo.load(contents).dump()
    if any(contents[len(token):]):
        raise ValueError('Unexpected bytes after the PDF timestamp token')
    return check_timestamp_token(token, digest, nonce, not_before=not_before)


def complete_document_timestamp(pdf_data, token_der, digest, nonce, *, not_before=None):
    """Embed ``token_der`` in the document timestamp reserved in ``pdf_data``.

    :return: the final PDF and the result of :func:`check_document_timestamp` on it
    :raise ValueError: when the reserved revision changed or the token does not match it
    """
    prepared, contents = _timestamp_revision(pdf_data)
    if prepared.digest != digest or any(contents):
        raise ValueError('The reserved PDF timestamp revision has changed')
    check_timestamp_token(token_der, digest, nonce, not_before=not_before)
    final_pdf = PdfSigner.fill_signature_placeholder(prepared, token_der)
    return final_pdf, check_document_timestamp(final_pdf, digest, nonce, not_before=not_before)
