-- disable l10n_th_edi_inet production environment
UPDATE res_company
   SET l10n_th_edi_inet_staging_mode = TRUE,
       l10n_th_edi_inet_authorization_code = NULL
 WHERE l10n_th_edi_inet_staging_mode IS NOT TRUE;
