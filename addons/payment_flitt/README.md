# Flitt

## Technical details

API: [Flitt API](https://docs.flitt.com/api/introduction/)

This module integrates Flitt using the generic payment with redirection flow based on form
submission provided by the payment module.

Test and live payments use the same API URL: the merchant account determines the mode.

## Supported features

- Payment with redirection flow
- Webhook notifications
- Full and partial refunds

## Not implemented features

- Manual capture
- Tokenization
- Open Banking and installments

## Module history

- `20.2`
  - The first version of the module is merged.

## Testing instructions

https://docs.flitt.com/api/testing/

**Merchant ID**: `1549901`

**Payment Key**: `test`

Use any future expiry date and any CVC code.

### VISA

**Card Number**: `4444555566661111` (3-D Secure, approved)

**Card Number**: `4444111166665555` (3-D Secure, declined)

### MasterCard

**Card Number**: `5555666644441111` (3-D Secure, approved)
