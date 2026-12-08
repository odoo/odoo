from __future__ import annotations
from abc import abstractmethod, ABC
from dataclasses import dataclass
from enum import Enum
from typing import Iterable
from lark import Tree

from dns import name
import dns.resolver
from ipaddress import IPv4Network, ip_address, IPv4Address, IPv6Address

from dns_spf_terms import SpfNoneResult, SpfPermError, SpfTempError, SpfQualifier, SpfMechanism, SpfCheckHostCtx
# from dns_spf_tools  import check_host
from dns_spf_record_grammar import parser7208macro

@dataclass
class SpfDirective(ABC):
    qualifier: SpfQualifier
    mechanism: SpfMechanism
    raw_value_tree: Tree  # unparsed by macros
    value: str      # after parsing; or immediately set for some directives/mechanisms
    requires_lookup: bool = False
    parsing_required_ptr_lookup = 0

    def __str__(self) -> str:
        qualifier = self.qualifier.name
        name = self.mechanism.name
        if hasattr(self, 'raw_value_tree'):
            value = str(self.raw_value_tree)
        else:
            value = self.value
        return f'{qualifier} {name} {value}'


    def __init__(self, value='', raw_value_tree = None):
        self.value = value
        if raw_value_tree:
            self.raw_value_tree = raw_value_tree
        self.qualifier = SpfQualifier.NEUTRAL

    @abstractmethod
    def evaluate_value_fulfills(self, domain:str, ip:str, sender:str, lookups:SpfCheckHostCtx) -> bool:
        """
        Evaluate whether the given parameters fulfill this domain.
        If it does, then the qualifier (+ - ~ ?) should be applied.
        If it doesn't, then more parameters should be sought.

        May require DNS lookup; in which case tje directive counts against the limit of 10 directives and modifiers
        that may perform a DNS lookup in any given SPF check.

        :param str domain: fully qualified domain name - "domain that provides the sought-after authorization"
            -> the domain that currently owns the SPF record
        :param str ip: IP of the sending mail server
        :param str sender: the "MAIL FROM" or "HELO" identity - domain name or IP of the sending mail server
        :param int lookups: how many DNS records have already been looked up (global limit of 10)
        :rtype: bool: whether the mechanism is fulfilled
        :rtype: int: new current lookup count after the mechanism has been evaluated, currently excluding P macro directives (TODO)

        :raise SpfPermError on exceeded SPF lookup limit
        :raise SpfTempError on dns lookup failure
        """
        pass
    
    def parse_raw_value(self, domain, ip, sender, lookups:SpfCheckHostCtx) -> str:
        """
        If this directive's mechanism has a macro, returns the expansion of the macro with given params..
        If this directive's mechanism has a static value, it needs no parsing and is returned as-is.
        :rtype: str value
        """
        if self.value:
            return self.value
        if not hasattr(self, 'raw_value_tree'):
            return ''
        transformer = lookups.macro_transformer
        result, required_ptr_lookup = transformer.expand_macro(
            tree=self.raw_value_tree,
            domain=domain,
            ip=ip,
            sender=sender,
            HELO=sender,
        )
        if required_ptr_lookup:
            lookups.increment()
        return result

@dataclass
class SpfDirectives(list[SpfDirective]):
    def __init__(self, iterable: Iterable[SpfDirective], lookups:SpfCheckHostCtx):
        super().__init__(iterable)
        self.lookups = lookups

    lookups:SpfCheckHostCtx
    redirect_modifier: SpfRedirectModifier | None = None
    explaination_modifier: SpfExplainationModifier | None = None

    def check_host(self, domain, ip, sender) -> tuple[SpfQualifier, str]:
        for directive in self:
            try:
                is_fulfilling = directive.evaluate_value_fulfills(domain, ip, sender, self.lookups)
            except SpfTempError as e:
                return SpfQualifier.TEMPERROR, str(e)
            except SpfPermError as e:
                print(e)
                return SpfQualifier.PERMERROR, str(e)
            except SpfNoneResult:
                continue
            if is_fulfilling and directive.qualifier in [SpfQualifier.PASS, SpfQualifier.FAIL, SpfQualifier.SOFTFAIL]:
                # If failure, append explaination message
                if directive.qualifier in [SpfQualifier.FAIL, SpfQualifier.SOFTFAIL]:
                    if self.explaination_modifier and (exp_msg := self.explaination_modifier.get_result(domain, ip, sender, self.lookups)):
                        return (directive.qualifier, exp_msg)
                return (directive.qualifier, '')

        # If nothing matched and redirect, fully delegate to redirection
        if self.redirect_modifier:
            domain_spec = self.redirect_modifier.get_result(domain, ip, sender, self.lookups)
            # try:
            #     spf_record = fetch_spf_record_value(domain_spec)
            # except (SpfTempError, SpfPermError, SpfNoneResult) as e:
            #     return (SpfQualifier.PERMERROR, str(e))
            # directives = SpfDirectives([], self.lookups)
            # interpreter = SPFRecordInterpreter()
            # tree = parser7208record.parse(spf_record)
            # interpreter.visit(tree)
            # directives = interpreter.directives
            # return directives.check_host(domain_spec, ip, sender)

            # Unlike in include, we fully delegate
            return self.lookups.check_host(domain_spec, ip, sender, self.lookups)

        # If nothing matched and no redirect, return NEUTRAL
        return (SpfQualifier.NEUTRAL, '')

class SpfAllDirective(SpfDirective):
    mechanism = SpfMechanism.all

    def evaluate_value_fulfills(self, domain, ip, sender, lookups):
        return True

class SpfIncludeDirective(SpfDirective):
    mechanism = SpfMechanism.include
    requires_lookup = True

    def evaluate_value_fulfills(self, domain, ip, sender, lookups):
        """
        For recursive evaluations, the domain portion of <sender> might not
        be the same as the <domain> argument when check_host() is initially
        evaluated.  In most other cases it will be the same (see Section 5.2
        below).  The overall DNS lookup limit for SPF terms described below
        in Section 4.6.4 must be tracked as a single global limit for all
        evaluations, not just for a single instance of a recursive
        evaluation.
        """
        domain_spec = self.parse_raw_value(domain, ip, sender, lookups)
        # try:
        #     lookups.increment()
        #     spf_record = fetch_spf_record_value(domain_spec)
        # except (SpfTempError, SpfPermError, SpfNoneResult) as e:
        #     return False
        # # pass lookup count to directives so it correctly gets incremented
        # directives = SpfDirectives([], lookups)

        # interpreter = SPFRecordInterpreter()
        # tree = parser7208record.parse(spf_record)
        # interpreter.visit(tree)
        # directives = interpreter.directives
        try:
            result = lookups.check_host(domain_spec, ip, sender, lookups)
            if result == SpfQualifier.PASS:
                return True
            else:
                return False
        except (SpfTempError, SpfPermError, SpfNoneResult):
            return False

"""
   1.  The <domain-spec> is expanded as per Section 7.

   2.  check_host() is evaluated with the resulting string as the
       <domain>.  The <ip> and <sender> arguments remain the same as in
       the current evaluation of check_host().

   3.  The recursive evaluation returns match, not-match, or an error.

   4.  If it returns match, then the appropriate result for the
       "include" mechanism is used (e.g., include or +include produces a
       "pass" result and -include produces "fail").

   5.  If it returns not-match or an error, the parent check_host()
       resumes processing as per the table below, with the previous
       value of <domain> restored.


from wikiped:
References the policy of another domain.
If that domain's policy passes, this mechanism passes.
However, if the included policy fails, processing continues.
To fully delegate to another domain's policy, the redirect extension must be used.
"""

class SpfADirective(SpfDirective):
    mechanism = SpfMechanism.a
    requires_lookup = True
    cidr_length:int = -1    # -1 means unspecified value

    def evaluate_value_fulfills(self, domain, ip, sender, lookups):
        """
        This mechanism matches if <ip> is one of the <target-name>'s IP
        addresses.  For clarity, this means the "a" mechanism also matches
        AAAA records.
        An address lookup is done on the <target-name> using the type of
        lookup (A or AAAA) appropriate for the connection type (IPv4 or
        IPv6).  The <ip> is compared to the returned address(es).  If any
        address matches, the mechanism matches.
        """
        if hasattr(self, 'raw_value_tree'):
            checked_domain = self.parse_raw_value(domain, ip, sender, lookups)
        else:
            #  If it is not provided, the <domain> from the check_host() arguments (see Section 4.1) is used as the <target-name>.
            checked_domain = domain
        ip_to_match = ip_address(ip)
        lookups.increment()
        answer = dns.resolver.resolve(checked_domain, 'A' if isinstance(ip_to_match, IPv4Address) else 'AAAA')
        return ip_to_match in [ip_address(rdata.address) for rdata in answer.rrset]

class SpfIp4Directive(SpfDirective):
    mechanism = SpfMechanism.ip4
    cidr_length:int = 32

    def evaluate_value_fulfills(self, domain, ip, sender, lookups):
        """
        These mechanisms test whether <ip> is contained within a given IP network.
        The <ip> is compared to the given network.  If CIDR prefix length
        high-order bits match, the mechanism matches.

        If ip4-cidr-length is omitted, it is taken to be "/32".  If
        ip6-cidr-length is omitted, it is taken to be "/128".  It is not
        permitted to omit parts of the IP address instead of using CIDR
        notations.  That is, use 192.0.2.0/24 instead of 192.0.2.
        """
        ip_network = self.parse_raw_value(domain, ip, sender, lookups)
        ip_network = IPv4Network(ip_network + f'/{self.cidr_length}')
        return ip in ip_network

class SpfIp6Directive(SpfDirective):
    mechanism = SpfMechanism.ip6
    cidr_length:int = 128

    def evaluate_value_fulfills(self, domain, ip, sender, lookups):
        """
        These mechanisms test whether <ip> is contained within a given IP network.
        The <ip> is compared to the given network.  If CIDR prefix length
        high-order bits match, the mechanism matches.

        If ip4-cidr-length is omitted, it is taken to be "/32".  If
        ip6-cidr-length is omitted, it is taken to be "/128".  It is not
        permitted to omit parts of the IP address instead of using CIDR
        notations.  That is, use 192.0.2.0/24 instead of 192.0.2.
        """
        ip_network = self.parse_raw_value(domain, ip, sender, lookups)
        ip_network = IPv4Network(ip_network + f'/{self.cidr_length}')
        return ip in ip_network

class SpfMxDirective(SpfDirective):
    requires_lookup = True
    mechanism = SpfMechanism.mx
    cidr_length:int = -1    # -1 means unspecified value

    def evaluate_value_fulfills(self, domain, ip, sender, lookups):
        # okay but what if theres several mx fields on the record. aaa
        # do i check for all of them or sth
        # TODO: what if several MX fields match (when theres several answers in general)
        """
        check_host() first performs an MX lookup on the <target-name>.  Then
        it performs an address lookup on each MX name returned.  The <ip> is
        compared to each returned IP address.  To prevent denial-of-service
        (DoS) attacks, the processing limits defined in Section 4.6.4 MUST be
        followed.  If the MX lookup limit is exceeded, then "permerror" is
        returned and the evaluation is terminated.  If any address matches,
        the mechanism matches.

        When evaluating the "mx" mechanism, the number of "MX" resource
        records queried is included in the overall limit of 10 mechanisms/
        modifiers that cause DNS lookups as described above.  In addition to
        that limit, the evaluation of each "MX" record MUST NOT result in
        querying more than 10 address records -- either "A" or "AAAA"
        resource records.  If this limit is exceeded, the "mx" mechanism MUST
        produce a "permerror" result.
        """

        check_domain = self.parse_raw_value(domain, ip, sender, lookups)
        if not check_domain:
            check_domain = domain
        answer = dns.resolver.resolve(check_domain, 'MX')
        lookups.increment(len(answer.rrset))
        dnsnames_to_query = [mx.exchange.to_text() for mx in answer.rrset]

        if len(dnsnames_to_query) > 10:
            raise SpfPermError(f'MX directive may not cause more than 10 A/AAAA records to be queried; attempting to query {len(dnsnames_to_query)}')
        
        ip = ip_address(ip)
        possible_ips = []
        record_type = 'A' if isinstance(ip, IPv4Address) else 'AAAA'
        for dnsname in dnsnames_to_query:
            try:
                answer = dns.resolver.resolve(dnsname, record_type)
                possible_ips += [ip_address(answer_ip.to_text()) for answer_ip in answer.rrset]
            except dns.resolver.NoAnswer:
                continue
        return ip in possible_ips, lookups

class SpfExistsDirective(SpfDirective):
    requires_lookup = True
    mechanism = SpfMechanism.exists
    """
    This mechanism is used to construct an arbitrary domain name that is
    used for a DNS A record query.  It allows for complicated schemes
    involving arbitrary parts of the mail envelope to determine what is
    permitted.

    exists           = "exists"   ":" domain-spec

    The <domain-spec> is expanded as per Section 7.  The resulting domain
    name is used for a DNS A RR lookup (even when the connection type is
    IPv6).  If any A record is returned, this mechanism matches.

    Domains can use this mechanism to specify arbitrarily complex
    queries.  For example, suppose example.com publishes the record:

        v=spf1 exists:%{ir}.%{l1r+-}._spf.%{d} -all
        
    The <target-name> might expand to
    "1.2.0.192.someuser._spf.example.com".  This makes fine-grained
    decisions possible at the level of the user and client IP address.
    """
    def evaluate_value_fulfills(self, domain, ip, sender, lookups):
        value = self.parse_raw_value(domain, ip, sender, lookups)
        try:
            lookups.increment()
            answer = dns.resolver.resolve(value, 'A')
            if len(answer.rrset):
                return True
        except dns.resolver.NoAnswer:
            return False
        return False

class SpfPtrDirective(SpfDirective):
    mechanism = SpfMechanism.ptr
    requires_lookup = True
    def evaluate_value_fulfills(self, domain, ip, sender, lookups):
        # Get validated domain names
        lookups.increment()
        validated_domain_names = lookups.get_validated_domain_names(ip)

        # Match that any validated name is equal to or a subdomain of this mechanism's domain
        domain_spec = self.parse_raw_value(domain, ip, sender, lookups)
        if not domain_spec:
            domain_spec = domain
        domain_name = name.from_text(domain_spec)
        return any(domain_name.is_subdomain(name.from_text(validated)) for validated in validated_domain_names)


class SpfModifierType(Enum):
    REDIRECT = 1
    EXPLAINATION = 2
    UNKNOWN = 0


@dataclass
class SpfModifier(ABC):
    name:SpfModifierType
    raw_value_tree:Tree

    def __init__(self, tree):
        self.raw_value_tree = tree

    def parse_raw_value(self, domain:str, ip:str, sender:str, lookups:SpfCheckHostCtx) -> tuple[str,bool]:
        """
        If this directive's mechanism has a macro, returns the expansion of the macro with given params..
        If this directive's mechanism has a static value, it needs no parsing and is returned as-is.
        :rtype: str expanded macro value
        :rtype: bool whether expanding the macro value required a DNS lookup (counts against the limit)
        """
        if not hasattr(self, 'raw_value_tree'):
            return '', False
        transformer = lookups.macro_transformer
        return transformer.expand_macro(
            tree=self.raw_value_tree,
            domain=domain,
            ip=ip,
            sender=sender,
            HELO=sender,
        )
    
    @abstractmethod
    def get_result(self, domain, ip, sender, lookups:SpfCheckHostCtx) -> str:
        pass

class SpfRedirectModifier(SpfModifier):
    name = SpfModifierType.REDIRECT

    def get_result(self, domain, ip, sender, lookups) -> str:
        lookups.increment()
        res, did_ptr_lookup =  self.parse_raw_value(domain, ip, sender, lookups)
        if did_ptr_lookup:
            lookups.increment()
        return res

class SpfExplainationModifier(SpfModifier):
    name = SpfModifierType.EXPLAINATION

    def get_result(self, domain, ip, sender, lookups) -> str:
        """
        Lookups are not incremented during an explaination evaluation
        """
        txt_domain = self.parse_raw_value(domain, ip, sender, lookups)
        try:
            ans = dns.resolver.resolve(txt_domain, 'TXT')
            if len(ans.rrset) != 1:
                # if more or less than one record is returned: proceed as if no modifier was given
                return ''
            macro = ''.join([string.decode() for string in ans.rrset[0].strings])

            tree = parser7208macro.parse(macro)
            transformer = lookups.macro_transformer
            result = transformer.expand_macro(
                tree=tree,
                domain=domain,
                ip=ip,
                sender=sender,
                HELO=sender,
                is_exp=True
            )
            return f'{txt_domain} explains: {result}'

        except dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.resolver.LifetimeTimeout, dns.resolver.NoNameservers:
            """
            If there are any DNS processing errors (any RCODE other than 0), or
            if no records are returned, or if more than one record is returned,
            or if there are syntax errors in the explanation string, then proceed
            as if no "exp" modifier was given.
            """
        return ''

class SpfUnknownModifier(SpfModifier):
    name = SpfModifierType.UNKNOWN
    unkwown_name_tree:Tree

    def get_result(self, domain, ip, sender, lookups) -> str:
        return ''
