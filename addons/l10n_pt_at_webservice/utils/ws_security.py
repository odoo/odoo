import base64
import os
from datetime import datetime, timezone

from cryptography import x509
from cryptography.hazmat.primitives import padding as symmetric_padding
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from odoo.tools import file_open

from odoo.addons.l10n_pt_at_webservice.const import PT_AT_WS_PUBLIC_KEY_PATH


def seal_username_token(username, password):
    """
    The WS-Security UsernameToken as the AT specifies it: the password and the creation time are encrypted
    with a new AES-128 key (AES/ECB/PKCS5), itself sent as the Nonce, encrypted with the AT's public key
    (RSA, PKCS#1 v1.5).

    :return: ``{'username', 'password', 'nonce', 'created'}``, the last three base64
    """
    key = os.urandom(16)
    created = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'
    return {
        'username': username,
        'password': _aes_encrypt(key, password),
        'nonce': _rsa_encrypt(key),
        'created': _aes_encrypt(key, created),
    }


def get_at_certificate_pem():
    """The AT's public key certificate (KpubSA) in PEM."""
    with file_open(PT_AT_WS_PUBLIC_KEY_PATH, 'rb') as f:
        return f.read()


def get_at_certificate_expiry():
    """The end of validity of the AT's public key certificate, as a naive UTC datetime."""
    certificate = x509.load_pem_x509_certificate(get_at_certificate_pem())
    # cryptography < 42 (Python < 3.12 in requirements.txt) only has the naive property.
    if hasattr(certificate, 'not_valid_after_utc'):
        return certificate.not_valid_after_utc.replace(tzinfo=None)
    return certificate.not_valid_after


def _rsa_encrypt(value):
    public_key = x509.load_pem_x509_certificate(get_at_certificate_pem()).public_key()
    return base64.b64encode(public_key.encrypt(value, padding.PKCS1v15())).decode('ascii')


def _aes_encrypt(key, value):
    padder = symmetric_padding.PKCS7(algorithms.AES.block_size).padder()
    padded = padder.update(value.encode('utf-8')) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.ECB()).encryptor()  # noqa: S305 - the AT's scheme
    return base64.b64encode(encryptor.update(padded) + encryptor.finalize()).decode('ascii')
