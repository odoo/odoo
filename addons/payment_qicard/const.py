PAYMENT_RETURN_ROUTE = "/payment/qicard/return"
WEBHOOK_ROUTE = "/payment/qicard/webhook"

# The currencies supported by QiCard, in ISO 4217 format.
SUPPORTED_CURRENCIES = ["IQD"]

# QiCard accepts two decimals, fewer than the minor units Odoo uses for these currencies.
CURRENCY_DECIMALS = {"IQD": 2}

# The codes of the default primary payment methods to activate.
DEFAULT_PAYMENT_METHOD_CODES = {"card"}

# Odoo payment method codes mapped to QiCard's lowercased `paymentSystem` values.
PAYMENT_METHODS_MAPPING = {"mastercard": "master_card"}

PAYMENT_STATUS_MAPPING = {
    "pending": (
        "CREATED",
        "FORM_SHOWED",
        "THREE_DS_METHOD_CALL_REQUIRED",
        "AUTHENTICATION_REQUIRED",
        "AUTHENTICATION_STARTED",
        "AUTHENTICATED",
        "INITIALIZED",
        "STARTED",
        "PROCESSING",  # Refunds only.
    ),
    "done": ("SUCCESS",),
    "cancel": ("EXPIRED",),
    "error": ("AUTHENTICATION_FAILED", "FAILED", "ERROR"),
}
