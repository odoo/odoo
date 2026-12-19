# QiCard

## Technical details

API: [QiCard Payment Gateway API](https://developers-gate.qi.iq/docs/api-endpoints/create-payment)

This module integrates QiCard using the generic payment with redirection flow based on form
submission provided by the payment module.

## Supported features

- Payment with redirection flow
- Webhook notifications, with optional RSA signature verification
- Full and partial refunds
- Tokenization, with or without payment

## Not implemented features

- Manual capture

## Module history

- `20.1`
  - The first version of the module is merged.

## Testing instructions

https://developers-gate.qi.iq/docs/api-auth/sandbox-test

### MasterCard

**Card Number**: `5213720304238582`

**Expiry Date**: `01/2032`

**CVC Code**: `642`
