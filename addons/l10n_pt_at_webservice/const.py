# The AT's classeDoc and tipoDoc of each document type, those of l10n_pt_sale and l10n_pt_stock included.
# classeDoc: SI = invoices and corrective documents, PY = receipts, WD = working documents,
#            MG = transport documents
PT_AT_DOCUMENT_TYPE_MAPPING = {
    'out_invoice':         {'classeDoc': 'SI', 'tipoDoc': 'FT'},  # Invoice
    'out_receipt':         {'classeDoc': 'SI', 'tipoDoc': 'FS'},  # Simplified invoice
    'out_invoice_receipt': {'classeDoc': 'SI', 'tipoDoc': 'FR'},  # Invoice/receipt
    'out_refund':          {'classeDoc': 'SI', 'tipoDoc': 'NC'},  # Credit note
    'debit_note':          {'classeDoc': 'SI', 'tipoDoc': 'ND'},  # Debit note
    'payment_receipt':     {'classeDoc': 'PY', 'tipoDoc': 'RG'},  # Other receipts
    'quotation':           {'classeDoc': 'WD', 'tipoDoc': 'OR'},  # Quotation
    'sales_order':         {'classeDoc': 'WD', 'tipoDoc': 'NE'},  # Sales order (nota de encomenda)
    'outgoing':            {'classeDoc': 'MG', 'tipoDoc': 'GT'},  # Transport guide
    'internal':            {'classeDoc': 'MG', 'tipoDoc': 'GA'},  # Own fixed assets movement guide
    'incoming':            {'classeDoc': 'MG', 'tipoDoc': 'GD'},  # Return note (guia de devolução)
}

PT_AT_MEIO_PROCESSAMENTO = 'PI'  # Programa Informático de Faturação

# Encrypts each request's AES key; the same certificate for every taxpayer.
# TODO: replace the test certificate with the one the AT sends.
PT_AT_WS_PUBLIC_KEY_PATH = 'l10n_pt_at_webservice/data/at_public_key.pem'
