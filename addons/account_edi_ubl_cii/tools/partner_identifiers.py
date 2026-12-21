import re

from odoo.tools.partner_identifier_validation import validate_email
from odoo.tools.translate import LazyTranslate

_lt = LazyTranslate(__name__)


CORNER_CASE_IDENTIFIERS_METADATA = {
    'EMAIL': {
        'scheme': 'EM',
        'countries': False,
        'validation_function': validate_email,
    },
    'GS1': {
        'sequence': 200,
        'scheme': '0209',
        'label': _lt('GS1 identification keys'),
        'help': _lt('GS1 identification keys for supply chain management.'),
        'countries': False,
    },
    'IBAN': {
        # EDI specific don't mix up with account_number
        'sequence': 200,
        'scheme': '9918',
        'label': _lt('IBAN'),
        'help': _lt('International Bank Account Number, used as an EDI identifier.'),
        'countries': False,
    },
}


ISO_6523_ICD_CODELIST = [
    '0002', '0003', '0004', '0005', '0006', '0007', '0008', '0009', '0010', '0011',
    '0012', '0013', '0014', '0015', '0016', '0017', '0018', '0019', '0020', '0021',
    '0022', '0023', '0024', '0025', '0026', '0027', '0028', '0029', '0030', '0031',
    '0032', '0033', '0034', '0035', '0036', '0037', '0038', '0039', '0040', '0041',
    '0042', '0043', '0044', '0045', '0046', '0047', '0048', '0049', '0050', '0051',
    '0052', '0053', '0054', '0055', '0056', '0057', '0058', '0059', '0060', '0061',
    '0062', '0063', '0064', '0065', '0066', '0067', '0068', '0069', '0070', '0071',
    '0072', '0073', '0074', '0075', '0076', '0077', '0078', '0079', '0080', '0081',
    '0082', '0083', '0084', '0085', '0086', '0087', '0088', '0089', '0090', '0091',
    '0093', '0094', '0095', '0096', '0097', '0098', '0099', '0100', '0101', '0102',
    '0104', '0105', '0106', '0107', '0108', '0109', '0110', '0111', '0112', '0113',
    '0114', '0115', '0116', '0117', '0118', '0119', '0120', '0121', '0122', '0123',
    '0124', '0125', '0126', '0127', '0128', '0129', '0130', '0131', '0132', '0133',
    '0134', '0135', '0136', '0137', '0138', '0139', '0140', '0141', '0142', '0143',
    '0144', '0145', '0146', '0147', '0148', '0149', '0150', '0151', '0152', '0153',
    '0154', '0155', '0156', '0157', '0158', '0159', '0160', '0161', '0162', '0163',
    '0164', '0165', '0166', '0167', '0168', '0169', '0170', '0171', '0172', '0173',
    '0174', '0175', '0176', '0177', '0178', '0179', '0180', '0183', '0184', '0185',
    '0186', '0187', '0188', '0189', '0190', '0191', '0192', '0193', '0194', '0195',
    '0196', '0197', '0198', '0199', '0200', '0201', '0202', '0203', '0204', '0205',
    '0206', '0207', '0208', '0209', '0210', '0211', '0212', '0213', '0214', '0215',
    '0216', '0217', '0218', '0219', '0220', '0221', '0222', '0223', '0224', '0225',
    '0226', '0227', '0228', '0229', '0230', '0231', '0232', '0233', '0234', '0235',
    '0236', '0237', '0238', '0239', '0240', '0241', '0242', '0243', '0244', '0245',
]


DEPRECATED_ELECTRONIC_ADDRESS_SCHEMES_CODELIST = [
    '0037', '0213', '9955', '0193',
]


ELECTRONIC_ADDRESS_SCHEMES = {
    '9923': _lt("Albania VAT"),
    '9922': _lt("Andorra VAT"),
    '0151': _lt("Australia ABN"),
    '9914': _lt("Austria UID"),
    '9915': _lt("Austria VOKZ"),
    '0208': _lt("Belgian Company Registry"),
    '9925': _lt("Belgian VAT"),
    '9924': _lt("Bosnia and Herzegovina VAT"),
    '9926': _lt("Bulgaria VAT"),
    '9934': _lt("Croatia VAT"),
    '9928': _lt("Cyprus VAT"),
    '9929': _lt("Czech Republic VAT"),
    '0096': _lt("Denmark P"),
    '0184': _lt("Denmark CVR"),
    '0198': _lt("Denmark SE"),
    '0191': _lt("Estonia Company code"),
    '9931': _lt("Estonia VAT"),
    '0037': _lt("Finland LY-tunnus"),
    '0216': _lt("Finland OVT code"),
    '0213': _lt("Finland VAT"),
    '0002': _lt("France SIRENE"),
    '0009': _lt("France SIRET"),
    '9957': _lt("France VAT"),
    '0225': _lt("France FRCTC Electronic Address"),
    '0240': _lt("France Register of legal persons"),
    '0246': _lt("German Electronic Business Address"),
    '0204': _lt("Germany Leitweg-ID"),
    '9930': _lt("Germany VAT"),
    '9933': _lt("Greece VAT"),
    '9910': _lt("Hungary VAT"),
    '0196': _lt("Iceland Kennitala"),
    '9935': _lt("Ireland VAT"),
    '0211': _lt("Italia Partita IVA"),
    '0097': _lt("Italia FTI"),
    '0188': _lt("Japan SST"),
    '0221': _lt("Japan IIN"),
    '0218': _lt("Latvia Unified registration number"),
    '9939': _lt("Latvia VAT"),
    '9936': _lt("Liechtenstein VAT"),
    '0200': _lt("Lithuania JAK"),
    '9937': _lt("Lithuania VAT"),
    '9938': _lt("Luxembourg VAT"),
    '9942': _lt("Macedonia VAT"),
    '0230': _lt("Malaysia"),
    '9943': _lt("Malta VAT"),
    '9940': _lt("Monaco VAT"),
    '9941': _lt("Montenegro VAT"),
    '0106': _lt("Netherlands KvK"),
    '0190': _lt("Netherlands OIN"),
    '9944': _lt("Netherlands VAT"),
    '0244': _lt("Nigeria Tax Identification"),
    '0192': _lt("Norway Org.nr."),
    '9945': _lt("Poland VAT"),
    '9946': _lt("Portugal VAT"),
    '9947': _lt("Romania VAT"),
    '9948': _lt("Serbia VAT"),
    '0195': _lt("Singapore UEN"),
    '9949': _lt("Slovenia VAT"),
    '0245': _lt("Slovakia DIČ (Tax identification number)"),
    '9950': _lt("Slovakia VAT"),
    '9920': _lt("Spain VAT"),
    '0007': _lt("Sweden Org.nr."),
    '9955': _lt("Sweden VAT"),
    '9927': _lt("Swiss VAT"),
    '0183': _lt("Swiss UIDB"),
    '9952': _lt("Turkey VAT"),
    '0235': _lt("UAE Tax Identification Number (TIN)"),
    '9932': _lt("United Kingdom VAT"),
    '9959': _lt("USA EIN"),
    '0060': _lt("DUNS Number"),
    '0088': _lt("EAN Location Code"),
    '0130': _lt("Directorates of the European Commission"),
    '0135': _lt("SIA Object Identifiers"),
    '0142': _lt("SECETI Object Identifiers"),
    '0193': _lt("UBL.BE party identifier"),
    '0199': _lt("Legal Entity Identifier (LEI)"),
    '0201': _lt("Codice Univoco Unità Organizzativa iPA"),
    '0202': _lt("Indirizzo di Posta Elettronica Certificata"),
    '0209': _lt("GS1 identification keys"),
    '0210': _lt("Codice Fiscale"),
    '9913': _lt("Business Registers Network"),
    '9918': _lt("S.W.I.F.T"),
    '9919': _lt("Kennziffer des Unternehmensregisters"),
    '9951': _lt("San Marino VAT"),
    '9953': _lt("Vatican VAT"),
    'AN': _lt("O.F.T.P. (ODETTE File Transfer Protocol)"),
    'AQ': _lt("X.400 address for mail text"),
    'AS': _lt("AS2 exchange"),
    'AU': _lt("File Transfer Protocol"),
    'EM': _lt("Electronic mail"),
}


ELECTRONIC_ADDRESS_SCHEMES_CODELIST = [
    '0002', '0007', '0009', '0037', '0060', '0088', '0096', '0097', '0106', '0130',
    '0135', '0142', '0147', '0151', '0154', '0158', '0170', '0177', '0183', '0184',
    '0188', '0190', '0191', '0192', '0193', '0194', '0195', '0196', '0198', '0199',
    '0200', '0201', '0202', '0203', '0204', '0205', '0208', '0209', '0210', '0211',
    '0212', '0213', '0215', '0216', '0217', '0218', '0221', '0225', '0230', '0235',
    '0240', '0244', '0245',  # 0xxx are also part of ICD codelist, but not 99xx
    '9910', '9913', '9914', '9915', '9918', '9919', '9920', '9922', '9923', '9924',
    '9925', '9926', '9927', '9928', '9929', '9930', '9931', '9932', '9933', '9934',
    '9935', '9936', '9937', '9938', '9939', '9940', '9941', '9942', '9943', '9944',
    '9945', '9946', '9947', '9948', '9949', '9950', '9951', '9952', '9953', '9957',
    '9959',
]


ELECTRONIC_ADDRESS_SCHEME_INVALID_CHARS_RE = re.compile(r'[^a-zA-Z\d\-._~]')


def normalize_vat_for_ubl(country_code, vat):
    if country_code == 'HU' and not vat.upper().startswith('HU'):
        vat = 'HU' + vat[:8]
    if country_code == 'DK' and not vat.upper().startswith('DK'):
        vat = f'DK{vat}'
    if country_code == 'NO' and not vat.upper().startswith('NO'):
        vat = f'NO{vat}'
    if country_code == 'NO' and vat[-3:] != 'MVA':
        vat += 'MVA'
    return vat
