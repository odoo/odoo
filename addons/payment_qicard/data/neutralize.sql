-- disable QiCard payment provider
UPDATE payment_provider
   SET qicard_username = NULL,
       qicard_password = NULL,
       qicard_terminal_id = NULL;
