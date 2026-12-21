# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tools import frozendict

# Routes for ABA PayWay redirection and webhook
PAYMENT_RETURN_ROUTE = "/payment/aba_payway/return"
WEBHOOK_ROUTE = "/payment/aba_payway/webhook"

# The currencies supported by ABA PayWay, in ISO 4217 format.
# See https://developer.payway.com.kh/ecommerce-checkout/purchase.
SUPPORTED_CURRENCIES = ("KHR", "USD")

# ABA PayWay-specific mapping of currency codes in ISO 4217 format to the number of decimals.
# Only currencies for which ABA PayWay does not follow the ISO 4217 norm are listed here.
CURRENCY_DECIMALS = frozendict({"KHR": 0})

# The codes of the default primary payment methods to activate
DEFAULT_PAYMENT_METHOD_CODES = frozenset({"aba_khqr", "card"})

# Mapping of payment method codes to ABA PayWay payment options
PAYMENT_METHODS_MAPPING = frozendict({
    "aba_khqr": "abapay_khqr",
    "alipay": "alipay",
    "card": "cards",
    "wechat_pay": "wechat",
})

# Mapping of ABA PayWay payment types, sent in webhook notifications, to payment method codes.
# Unlike other mappings, it maps provider codes to Odoo codes, as several payment types can map to
# the same payment method.
PAYMENT_TYPES_MAPPING = frozendict({
    "ABA Pay": "aba_khqr",
    "KHQR": "aba_khqr",
    "Alipay": "alipay",
    "Wechat": "wechat_pay",
    "VISA": "visa",
    "MC": "mastercard",
    "JCB": "jcb",
    "CUP": "unionpay",
})

# Mapping of transaction states to ABA PayWay payment status codes.
# See https://developer.payway.com.kh/ecommerce-checkout/check-transaction.
PAYMENT_STATUS_MAPPING = frozendict({"done": ("0",), "cancel": ("7",), "error": ("3",)})

# The payment status code returned by the check transaction API for transactions not paid yet,
# e.g., when the return route is reached before the payment is completed
UNPAID_PAYMENT_STATUS = "2"

# The keys of the outgoing requests to include in the signature, in the order in which they must be
# concatenated. Incoming notifications are signed over all their keys, sorted.
SIGNATURE_KEYS = frozendict({
    "purchase": (
        "req_time",
        "merchant_id",
        "tran_id",
        "amount",
        "payment_option",
        "return_url",
        "continue_success_url",
        "currency",
        "lifetime",
        "skip_success_page",
    ),
    "check_transaction": ("req_time", "merchant_id", "tran_id"),
})
