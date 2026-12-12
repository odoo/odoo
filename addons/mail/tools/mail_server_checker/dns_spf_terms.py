from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from odoo.addons.mail.tools.mail_server_checker.dns_spf_macro_parser import RFC7208MacroTransformer
# from dns_spf_tools import SPFRecordInterpreter

class SpfPermError(Exception):
    """
    Modifiers are name/value pairs that provide additional information.
    Modifiers always have an "=" separating the name and the value.

    The modifiers defined in this document ("redirect" and "exp") SHOULD
    appear at the end of the record, after all mechanisms, though
    syntactically they can appear anywhere in the record.  Ordering of
    these two modifiers does not matter.  These two modifiers MUST NOT
    appear in a record more than once each.  If they do, then
    check_host() exits with a result of "permerror".
    """
    pass

class SpfTempError(Exception):
    """
    If there are any DNS processing errors (any RCODE other than 0), or
    if no records are returned, or if more than one record is returned,
    or if there are syntax errors in the explanation string, then proceed
    as if no "exp" modifier was given.
    """
    pass

class SpfNoneResult(Exception):
    """
    RFC7208 4.5:
    If the resultant record set includes no records, check_host()
    produces the "none" result.
    """

class SpfQualifier(Enum):
    # mechanism qualifiers
    NEUTRAL = 0
    PASS = 2
    SOFTFAIL = 3
    FAIL = 4

    # not technically mechanism qualifiers, but might be useful??? (TODO delete and use exceptions)
    NONE = 1
    TEMPERROR = 10
    PERMERROR = 11

class SpfMechanism(Enum):
    all = 0
    include = 1
    a = 2
    mx = 3
    ptr = 4
    ip4 = 5
    ip6 = 6
    exists = 7

@dataclass
class SpfCheckHostCtx(dict):
    # record_interpreter:SPFRecordInterpreter
    macro_transformer:RFC7208MacroTransformer
    get_validated_domain_names:Callable
    check_host:Callable
    def __init__(self, transformer:RFC7208MacroTransformer, get_validated_domain_names:Callable, check_host:Callable):
        super().__init__()
        self['value'] = 0
        # self.record_interpreter = interpreter
        self.macro_transformer = transformer
        self.get_validated_domain_names = get_validated_domain_names
        self.check_host = check_host
    
    def increment(self, count:int = 1):
        if count > 0:
            self['value'] += count
        if self['value'] > 10:
            raise SpfPermError('Global lookup limit of 10 for a single SPF query has been exceeded. See RFC7208 §4.6.4 for more information.')

    def reset(self):
        self['value'] = 0
