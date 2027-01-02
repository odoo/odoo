-- disable Flitt payment provider
UPDATE payment_provider
   SET flitt_merchant_id = NULL,
       flitt_payment_key = NULL;
