from __future__ import annotations
from ipaddress import IPv4Address, IPv6Address
from typing import Iterable

from lark import v_args
from lark.visitors import Interpreter

from odoo.addons.mail.tools.mail_server_checker.dns_spf_terms import SpfCheckHostCtx, SpfMechanism, SpfQualifier, SpfNoneResult, SpfPermError, SpfTempError
from odoo.addons.mail.tools.mail_server_checker.dns_spf_parser_classes import SpfDirective, SpfDirectives, SpfADirective, SpfAllDirective, SpfExistsDirective, SpfExplainationModifier, SpfIncludeDirective, SpfIp4Directive, SpfIp6Directive, SpfMxDirective, SpfPtrDirective, SpfRedirectModifier, SpfUnknownModifier


@v_args(inline=True)
class SPFRecordInterpreter(Interpreter):
    directives:SpfDirectives

    def __init__(self, ctx:SpfCheckHostCtx):
        self.directives = SpfDirectives([], ctx)

    # def clear_directives(self):
    #     self.directives = SpfDirectives([])

    def fdirective(self, *children):
        # children is of len 1 or 2
        if len(children) == 2:
            [qualifier_tree, mechanism_tree] = children
            qualifier = self.visit(qualifier_tree)
        else:
            qualifier = SpfQualifier.PASS
            mechanism_tree = children[0]
        new_directive:SpfDirective = self.visit(mechanism_tree)[0]
        new_directive.qualifier = qualifier
        self.directives.append(new_directive)

    def fmodifier(self, child):
        modifier = self.visit(child)
        if isinstance(modifier, SpfRedirectModifier):
            if self.directives.redirect_modifier:
                raise SpfPermError('Modifier Redirect is not allowed more than once in a SPF record')
            self.directives.redirect_modifier = modifier
        if isinstance(modifier, SpfExplainationModifier):
            if self.directives.explaination_modifier:
                raise SpfPermError('Modifier Explaination is not allowed more than once in a SPF record')
            self.directives.explaination_modifier = modifier
    
    # def qualifier(self, tok) -> SpfQualifier:
    #     return self.fqualifier(tok)
    
    def qualifier(self, tok) -> SpfQualifier:
        match tok:
            case '-':
                return SpfQualifier.FAIL
            case '~':
                return SpfQualifier.SOFTFAIL
            case '?':
                return SpfQualifier.NEUTRAL
            case '+':
                return SpfQualifier.PASS
        raise Exception('Qualfier matcher failed.')
    
    def fmec_all(self):
        return SpfAllDirective()

    def fmec_include(self, domain_spec):
        directive = SpfIncludeDirective()
        directive.raw_value_tree = domain_spec

    def fmec_a(self, *children):
        # children is of length 1 to 2
        # TODO uninline
        domain_spec = ''
        dual_cidr_length = [32, 128]
        for branch in children:
            if not branch:
                continue
            elif branch.data == 'domain_spec':
                domain_spec = branch
            elif branch.data == 'dual_cidr_length':
                dual_cidr_length = self.visit(branch)
            else:
                raise Exception('??')
        directive = SpfADirective()
        directive.ip4_cidr_length, directive.ip6_cidr_length = dual_cidr_length
        directive.raw_value_tree = domain_spec
        return directive

    def fmec_mx(self, *children):
        # children is of length 0 to 2
        # TODO uninline
        domain_spec = ''
        dual_cidr_length = [32, 128]
        for branch in children:
            if not branch:
                continue
            elif branch.data == 'domain_spec':
                domain_spec = branch
            elif branch.data == 'dual_cidr_length':
                dual_cidr_length = self.visit(branch)
            else:
                raise Exception('??')
        directive = SpfMxDirective()
        directive.ip4_cidr_length, directive.ip6_cidr_length = dual_cidr_length
        directive.raw_value_tree = domain_spec
        return directive

    def dual_cidr_length(self, ipv4_cidr_branch, ipv6_cidr_branch):
        ip4cidr = self.visit(ipv4_cidr_branch) if ipv4_cidr_branch else 32
        ip6cidr = self.visit(ipv6_cidr_branch) if ipv6_cidr_branch else 128
        return [ip4cidr, ip6cidr]


    def fmec_ptr(self, domain_spec=None):
        directive = SpfPtrDirective()
        if domain_spec:
            directive.raw_value_tree = domain_spec
        return directive

    def fmec_ip4(self, ip4_network, ip4_cidr_length=None):
        ip4:IPv4Address = self.visit(ip4_network)
        cidr_length = 32
        if ip4_cidr_length:
            cidr_length = self.visit(ip4_cidr_length)
        directive = SpfIp4Directive()
        # directive.raw_value = ip4.exploded
        directive.value = ip4.exploded
        directive.cidr_length = cidr_length
        return directive

    def fmec_ip6(self, ip6_network, ip6_cidr_length=None):
        ip6:IPv6Address = self.visit(ip6_network)
        cidr_length = 128
        if ip6_cidr_length:
            cidr_length = self.visit(ip6_cidr_length)
        directive = SpfIp6Directive()
        # directive.raw_value = ip6.exploded
        directive.value = ip6.exploded
        directive.cidr_length = cidr_length
        return directive

    def fmec_exists(self, domain_spec):
        directive = SpfExistsDirective()
        directive.raw_value_tree = domain_spec
        return directive


    def fip4network(self, *children) -> IPv4Address:
        ip4 = ''.join(children)
        return IPv4Address(ip4)

    def fip6network(self, *children) -> IPv6Address:
        ip6 = ''.join(children)
        return IPv6Address(ip6)

    def fip4cidrlength(self, *children) -> int:
        cidr = children[1:]
        cidr = int(''.join(cidr))
        if cidr > 32:
            raise Exception(f'Invalid cidr length {cidr} > 32')
        return cidr

    def fip6cidrlength(self, *children) -> int:
        cidr = children[1:]
        cidr = int(''.join(cidr))
        if cidr > 128:
            raise Exception(f'Invalid cidr length {cidr} > 128 ')
        return cidr

    def fmod_redirect(self, domain_spec):
        modifier = SpfRedirectModifier(domain_spec)
        modifier.raw_value_tree = domain_spec
        return modifier

    def fmod_explaination(self, domain_spec):
        modifier = SpfExplainationModifier(domain_spec)
        modifier.raw_value_tree = domain_spec
        return modifier

    def fmod_unknown(self, name, macro_string):
        # Unknown modifiers are ignored.
        # TODO test
        modifier = SpfUnknownModifier(macro_string)
        modifier.unkwown_name_tree = name
        return modifier
