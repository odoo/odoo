-- disable the QRIS credentials, stored on the bank accounts
UPDATE res_partner_bank
   SET l10n_id_qris_api_key = 'dummy',
       l10n_id_qris_mid = 'dummy'
 WHERE l10n_id_qris_api_key IS NOT NULL;
