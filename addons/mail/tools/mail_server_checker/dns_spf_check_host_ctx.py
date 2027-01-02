

import dns.resolver
from dns.reversename import from_address
from ipaddress import IPv4Address, ip_address

from odoo import models
from odoo.addons.mail.tools.mail_server_checker.dns_spf_terms import SpfNoneResult, SpfPermError, SpfQualifier, SpfTempError
from odoo.addons.mail.tools.mail_server_checker.dns_spf_record_grammar import parser7208record
from odoo.addons.mail.tools.mail_server_checker.dns_spf_macro_parser import RFC7208MacroTransformer
from odoo.addons.mail.tools.mail_server_checker.dns_spf_record_parser import SPFRecordInterpreter


class SpfCheckHostCtx(models.TransientModel):
    """
    This is a helper class that runs check_host methods in accordance to RFC 7208.
    It is made into an Odoo class to take advantage of the Odoo extending-on-inheritance
    behavior. See spf_check_host_ctx
    """
    _inherit = 'mail.spf.check.host'

    # TODO: this will be the same macro transformer for all instances, won't it? could that be an issue?
    macro_transformer = RFC7208MacroTransformer()

    def new(self, *args, **kwargs):
        ret = super().new(*args, **kwargs)
        # self.macro_transformer = RFC7208MacroTransformer()
        return ret

    def fetch_spf_record_value(self, domain):
        """
        :param str domain: the full domain name for which a SPF record is fetched
        :rtype: str spf_record: the string representation of the fetched SPF record, 'v=spf1 ' included
        :raises SpfPermError: if several SPF records exist for this domain
        :raises SpfNoneResult: if no SPF records exist for this domain  
        :raises SpfTempError if query failed for other reasons
        """
        try:
            dns_answer = self.resolve(domain, 'TXT')
            txt_records = [s.decode().lower() for rdata in dns_answer.rrset for s in rdata.strings]
            spf_records = [s for s in txt_records if s.startswith('v=spf1 ')]
        except (dns.resolver.NXDOMAIN, dns.resolver.NoNameservers, dns.exception.Timeout) as e:
            raise SpfTempError(f'DNS query failed for domain {domain}: {str(e)}.')
        except dns.resolver.NoAnswer as e:
            raise SpfNoneResult(f'No SPF records exist for domain {domain}')
        if len(spf_records) > 1:
            raise SpfPermError(f'Domain {domain} should have 1 SPF record, but it has {len(spf_records)}')

        return spf_records[0]

    def get_validated_domain_names(self, ip:str) -> list:
        """
            This method returns a list of validated domain names for the given ip.
            As the same process is used by both the ptr mechanism and the p macro, it is extracted here.
            Remember that getting validated domain names causes a single DNS PTR query, counted agains
            the 10 DNS query limit defined by paragraph 4.6.4 of RFC 7208. 
            :param str ip: ip to reverse-lookup
            :raises SpfPermError if more than 10 A or AAAA resource records are queried during this operation
            :rtype: list[str] of validated domain names
        """
        # First, perform a reverse lookup on our passed IP, and record DNS names to be queried.
        query = from_address(ip)
        try:
            answer = self.resolve(query, 'PTR')
            dnsnames_to_query = [d.to_text() for d in answer.rrset]
        except dns.resolver.LifetimeTimeout, dns.resolver.NoAnswer, dns.resolver.NXDOMAIN:
            #  If a DNS error occurs while doing the PTR RR lookup, then this mechanism fails to match
            return []
        if len(dnsnames_to_query) > 10:
            # 5.5: If [Section 4.6.4 query limits] are exceeded, processing is terminated and the mechanism does not match.
            raise SpfPermError('When evaluating the PTR mechanism or the p macro, no more than 10 A or AAAA records may be queried.')

        # Query obtained DNS names to validate them. DNS names are validated if our passed IP is among their IPs.
        ip = ip_address(ip)
        validated_domain_names = []
        record_type = 'A' if isinstance(ip, IPv4Address) else 'AAAA'
        for dnsname in dnsnames_to_query:
            try:
                answer = self.resolve(dnsname, record_type)
                if ip in [ip_address(answer_ip.to_text()) for answer_ip in answer.rrset]:
                    validated_domain_names.append(dnsname)
            except dns.resolver.LifetimeTimeout, dns.resolver.NXDOMAIN:
                continue

        return validated_domain_names

    def _check_host(self, domain:str, ip:str, sender:str) -> tuple[SpfQualifier, str]:
        """
        CHECK_HOST function as outlined in RFC7208
        Key differences:
        - This function is not used upon receiving an email; it is a prediction tool used to determine whether sending email from
        a given alias and with a given mail server is likely to get accepted by receiving mail servers.
        - It assumes you, the prospective predictor know which mail server (IP, and domain..?) will be sending the actual email.
        - It assumes the future mail's Sender and HELO values are equal.
        - 

        :param domain str: some.example.com
        :param ip str: 21.1.4.12 or 5132::ff
        :param sender str: admin@some.example.com
        :param lookups SpfCheckHostCtx: internal parameter used to keep track of how many DNS lookups have occured
            during a single execution
        :rdata: SpfQualifier result: SpfQualifier, exp: str]: result as a SpfQualifier (PASS is a match)
        :rdata: explaination str: explaination string if the check failed with a host-specified reason 
        """
        if not self:
            self = self.new()
        self.ensure_one()

        try:
            spf_record = self.fetch_spf_record_value(domain)
        except SpfTempError as e:
            return SpfQualifier.TEMPERROR, str(e)
        except SpfPermError as e:
            return SpfQualifier.PERMERROR, str(e)
        except SpfNoneResult as e:
            return SpfQualifier.NONE, str(e)

        interpreter = SPFRecordInterpreter(self)
        tree = parser7208record.parse(spf_record)
        interpreter.visit(tree)
        directives = interpreter.directives
        return directives._check_host(domain, ip, sender)