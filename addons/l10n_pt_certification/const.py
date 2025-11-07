PT_CERTIFICATION_NUMBER = "9999"  # TODO: Fill with Certificate number provided by the Tax Authority

# The generic NIF of a final consumer.
L10N_PT_GENERIC_NIF = '999999990'

# Limits of a simplified invoice (FS), in EUR.
PT_SIMPLIFIED_INVOICE_GOODS_LIMIT = 1000.0
PT_SIMPLIFIED_INVOICE_SERVICES_LIMIT = 100.0

# The designations printed on the documents, as the AT names them (Portaria 302/2016, fields 4.1.4.8, 4.2.3.8,
# 4.3.4.8 and 4.4.4.6).
PT_DOCUMENT_TYPE_DESIGNATIONS = {
    'out_invoice': "Fatura",
    'out_receipt': "Fatura simplificada",
    'out_invoice_receipt': "Fatura-recibo",
    'out_refund': "Nota de crédito",
    'debit_note': "Nota de débito",
    'payment_receipt': "Recibo",
    'quotation': "Orçamento",
    'sales_order': "Nota de encomenda",
    'outgoing': "Guia de transporte",
    'internal': "Guia de movimentação de ativos fixos próprios",
    'incoming': "Guia de devolução",
}

# Exemption reasons whose base is reported in the QR code's L field, not as exempt: operations not subject to VAT,
# and margin schemes (QR code specification v1.1, section 4; FAQ 4129).
PT_QR_NOT_SUBJECT_EXEMPTION_REASONS = ('M12', 'M13', 'M14', 'M15', 'M99')

# A Portuguese postal code (e.g. 1000-150), for `re.fullmatch`.
PT_POSTAL_CODE_RE = r'[0-9]{4}-[0-9]{3}'
