from odoo import _, api, fields, models

from typing import TYPE_CHECKING

from dns.name import Name
from dns.rdatatype import RdataType

from odoo.addons.mail.tools.mail_server_checker.dns_spf_terms import SpfPermError, SpfQualifier
from dns.resolver import Answer, resolve, NoAnswer, NXDOMAIN, Timeout, NoNameservers

from odoo.exceptions import ValidationError
from odoo.tools import SQL

if TYPE_CHECKING:
    from odoo.addons.mail.tools.mail_server_checker.dns_spf_macro_parser import RFC7208MacroTransformer
class SpfCheckHostCtx(models.TransientModel):
    """
    This is a helper class that runs check_host methods in accordance to RFC 7208.
    It is made into an Odoo class to take advantage of the Odoo extending-on-inheritance
    behavior. See spf_check_host_ctx
    """
    _name = 'mail.spf.check.host'
    _description = 'Module that runs a check_host() method in accordance to RFC 7208'
    macro_transformer:RFC7208MacroTransformer = None
    # todo: is having no instance truly a good solution...?
    # Seems to work decently in testing but might not be a good idea
    # transient model cleaning might cause issues???
    # _auto = False # No table
    # _table_sql = SQL('(0)')
    query_cache = fields.Json(default={})
    _transient_max_hours = 1
    _log_access = True
    lookup_count = fields.Integer(default=0)
    
    def increment(self, count:int = 1):
        if count > 0:
            self.lookup_count += count
        if self.lookup_count > 10:
            raise SpfPermError('Global lookup limit of 10 for a single SPF query has been exceeded. See RFC7208 §4.6.4 for more information.')

    def reset(self):
        self.lookup_count = 0

    def resolve(self, query:str, rdtype:str, in_global_limit:bool=True) -> Answer:
        """
        Query nameservers to find the answer to the question.

        This is a wrapper around dns.resolver.resolve().
        It centralizes lookup count increases.
        It permits adding an answer cache, if the same queries are performed several times in a row.
        Note that hitting the cache should still increment the lookup count.

        TODO storing answers in cache is maybe a bit overkill; consider only storing and returning rrsets?

        See dns.resolver.Resolver.resolve for more information on parameters query and rdtype.
        :param in_global_limit bool: whether this resolution counts in the global 10 resolution limit for a check_host call
        """
        # if in_global_limit:
        #     self.increment()
        try:
            answer = self.query_cache[query][rdtype]
        except KeyError:
            answer = resolve(query, rdtype)
            self.query_cache.setdefault(query, {})[rdtype] = answer
        return answer

    def check_host(self, domain:str, ip:str, sender:str):
        if not self:
            self = self.new()
        self.reset()
        return self._check_host(domain, ip, sender)

    def _check_host(self, domain:str, ip:str, sender:str) -> tuple[SpfQualifier, str]:
        # TODO check_host -> _check_host, directives & stuff should only call _check_host
        # check_host can then reset the lookup count
        raise Exception('Should be overriden')

    def get_validated_domain_names(self, ip:str) -> list:
        raise Exception('Should be overriden')

    def fetch_spf_record_value(self, domain):
        raise Exception('Should be overriden')

    @api.model
    def check_host_mailserver_domain(self, sender_email, mail_server_domain) -> dict:
        mail_server_ips = []
        try:
            mail_server_ips += [rdata.to_text() for rdata in resolve(mail_server_domain, 'A').rrset]
        except NoAnswer, NXDOMAIN, NoNameservers, Timeout:
            pass
        try:
            mail_server_ips += [rdata.to_text() for rdata in resolve(mail_server_domain, 'AAAA').rrset]
        except NoAnswer, NXDOMAIN, NoNameservers, Timeout:
            pass
        if not mail_server_ips:
            raise ValidationError(_('Domain name does not exist or DNS servers are unreachable'))

        answers = {ip: self.check_host_mailserver_ip(sender_email, ip) for ip in mail_server_ips}
        return answers

    @api.model
    def check_host_mailserver_ip(self, sender_email, mail_server_ip):
        # todo: email should be correctly fomatted, how can we be sure it is?
        sender_domain = sender_email.split('@')[1]
        return self.check_host(sender_domain, mail_server_ip, sender_email)

