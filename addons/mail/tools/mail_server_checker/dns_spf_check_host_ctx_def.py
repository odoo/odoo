from odoo import fields, models


from typing import TYPE_CHECKING

from dns.name import Name
from dns.rdatatype import RdataType

from odoo.addons.mail.tools.mail_server_checker.dns_spf_terms import SpfPermError, SpfQualifier
from dns.resolver import Answer, resolve

from odoo.tools import SQL

if TYPE_CHECKING:
    from odoo.addons.mail.tools.mail_server_checker.dns_spf_macro_parser import RFC7208MacroTransformer

# class SpfCheckHostCtx(models.TransientModel)
class SpfCheckHostCtx(models.TransientModel):
    """
    This is a helper class that runs check_host methods in accordance to RFC 7208.
    It is made into an Odoo class to take advantage of the Odoo extending-on-inheritance
    behavior. See spf_check_host_ctx
    """
    _name = 'mail.spf.check.host'
    _description = 'Module that runs a check_host() method in accordance to RFC 7208'
    # record_interpreter:SPFRecordInterpreter
    macro_transformer:RFC7208MacroTransformer = None
    _auto = False
    _table_sql = SQL('(0)')
    _log_access = True
    lookup_count = fields.Integer(default=0)
    # def __init__(self, transformer:RFC7208MacroTransformer, get_validated_domain_names:Callable, check_host:Callable):
    #     # super().__init__()
    #     self.lookup_count = 0
    #     # self.record_interpreter = interpreter
    #     self.macro_transformer = transformer
    #     self.get_validated_domain_names = get_validated_domain_names
    #     self.check_host = check_host
    
    def increment(self, count:int = 1):
        if count > 0:
            self.lookup_count += count
        if self.lookup_count > 10:
            raise SpfPermError('Global lookup limit of 10 for a single SPF query has been exceeded. See RFC7208 §4.6.4 for more information.')

    def reset(self):
        self.lookup_count = 0

    def resolve(self, query: Name | str, rdtype: RdataType | str, in_global_limit:bool=True) -> Answer:
        """
        Query nameservers to find the answer to the question.

        This is a wrapper around dns.resolver.resolve().
        This is done so that this method can be overriden in tests, to provide fabricated results.

        See dns.resolver.Resolver.resolve for more information on parameters query and rdtype.
        :param in_global_limit bool: whether this resolution counts in the global 10 resolution limit for a check_host call
        """
        return resolve(query, rdtype)
    
    def check_host(self, domain:str, ip:str, sender:str) -> tuple[SpfQualifier, str]:
        raise Exception('Should be overriden')

    def get_validated_domain_names(self, ip:str) -> list:
        raise Exception('Should be overriden')

    def fetch_spf_record_value(self, domain):
        raise Exception('Should be overriden')


