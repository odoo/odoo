PAYMENT_RETURN_ROUTE = "/payment/flitt/return"
WEBHOOK_ROUTE = "/payment/flitt/webhook"

# The currencies supported by Flitt, in ISO 4217 format.
# See https://docs.flitt.com/api/currencies/.
SUPPORTED_CURRENCIES = ["AMD", "AZN", "EUR", "GEL", "KZT", "MDL", "USD", "UZS"]

# The codes of the default primary payment methods to activate.
DEFAULT_PAYMENT_METHOD_CODES = {"card"}

# Odoo payment method codes mapped to Flitt's lowercased `card_type` values.
PAYMENT_METHODS_MAPPING = {"amex": "american express"}

PAYMENT_STATUS_MAPPING = {
    "pending": ("created", "processing"),
    "done": ("approved",),
    "cancel": ("expired", "reversed"),
    "error": ("declined",),
}
