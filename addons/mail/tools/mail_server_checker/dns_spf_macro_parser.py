from __future__ import annotations
import re
import time
from typing import TYPE_CHECKING

from dns import name
from lark import Tree, v_args, Transformer
import ipaddress

if TYPE_CHECKING:
    from odoo.addons.mail.tools.mail_server_checker.dns_spf_terms import SpfCheckHostCtx


@v_args(inline=True)
class RFC7208MacroTransformer(Transformer):
    dns_lookups = 0        

    def expand_macro(
            self,
            tree:Tree,
            domain:str,
            ip:str,
            sender:str,
            HELO:str,
            ctx,
            ptr_domain='',
            is_exp=False
        ) -> tuple[str, int]:
        """
        :param Tree lark tree of the macro
        :param str domain
        :param str ip
        :param str sender
        :param str HELO (matches sender for our purposes)
        :param str ptr_domain (pre-fill P macro result, for testing purposes) # TODO remove
        :param bool is_exp: whether the macro is parameter of an EXP modifier (affects availability of certain macro expansions)
        :rtype: str: result of the expanded macro
        :rtype int: how many PTR records needed looked up by a P macro (0 or 1)
        """
        self.init_expansion_params(domain, ip, sender, HELO, ctx, ptr_domain, is_exp)
        result = self.transform(tree)
        return result, self.dns_lookups

    def init_expansion_params(
            self,
            domain:str,
            ip:str,
            sender:str,
            HELO:str,
            ctx:SpfCheckHostCtx,
            ptr_domain:str='',
            is_exp: bool=False,
        ):
        structured_ip = ipaddress.ip_address(ip)
        self.dns_lookups = 0

        # s = <sender> strong-bad@email.example.com
        self.s = sender
        # l = local-part of <sender> strong-bad
        # o = domain of <sender> email.example.com (based on sender)
        [ self.l, self.o ] = sender.split('@')
        # d = <domain> email.example.com (based on domain)
        self.d = domain
        # i = <ip> (ipv6: dot-format address) (intended for use with %{ir})
        if isinstance(structured_ip, ipaddress.IPv4Address):
            self.i = structured_ip.exploded
        else:
            # IPv6 addresses need to be in dot-format (5.3.2.1.0.f.f.3...)
            self.i = '.'.join([str(i) for i in structured_ip.exploded if i != ':'])
        # p = the validated domain name of <ip> (do not use)
        # The "p" macro expands to the validated domain name of <ip>.  The
        # procedure for finding the validated domain name is defined in
        # Section 5.5.  If the <domain> is present in the list of validated
        # domains, it SHOULD be used.  Otherwise, if a subdomain of the
        # <domain> is present, it SHOULD be used.  Otherwise, any name from the
        # list can be used.  If there are no validated domain names or if a DNS
        # error occurs, the string "unknown" is used.
        #
        if ptr_domain:
            validated_domain_names = [ptr_domain]
        else:
            validated_domain_names = ctx.get_validated_domain_names(ip)
        
        validated_domain_names = [name.from_text(dname) for dname in validated_domain_names]
        domain_name = name.from_text(domain)
        p = False
        if not validated_domain_names:
            p = 'unknown'
        elif domain_name in validated_domain_names:
            p = domain_name.to_text()
        else:
            p = next(iter(dname.to_text() for dname in validated_domain_names if dname.is_subdomain(domain_name)), False)
        if not p:
            p = validated_domain_names[0].to_text()
        self.p = p


        # self.p = ptr_domain
        # v = the string "in-addr" if <ip> is ipv4, or "ip6" if <ip> is ipv6
        if isinstance(structured_ip, ipaddress.IPv6Address): # IPv6
            self.v = 'ip6'
        else: # IPv4
            self.v = 'in-addr'

        # h = HELO/EHLO domain
        self.h = HELO

        # The following macro letters are allowed only in "exp" text:

        # c = SMTP client IP (easily readable format)
        self.c = ip
        # r = domain name of host performing the check
        # TODO change to base_url
        self.r = 'LOCALYOU'
        # t = current timestamp
        self.t = str(int(ctx.env.cr.now().timestamp()))

        self.is_exp = is_exp

    def __default__(self, data, children, meta):
        if not children:
            return ''
        return ''.join(children)

    def fmacroexpand(self, child:str):
        # children is either an escape or a macro expansion, already expanded. One child
        return child

    def fexpansion(self, expanded:str, transformer:tuple, *delimiters):
        # children has a macroletter (transformed into its expended form) and a child
        # fexpansion has as children: macro_letter (fmacroletter), transformers (ftransformer), delimeter*
        # we need not care for delimeters
        (digits, reverse)  = transformer
        if digits or reverse or delimiters:
            if not delimiters:
               ar = expanded.split('.')
            else:
                delimiters_re = rf'[\{'\\'.join(d for d in delimiters)}]'
                ar = re.split(delimiters_re, expanded)
            if reverse:
                ar = ar[::-1]
            if digits != None:
                ar = ar[-digits::]
            expanded = '.'.join(ar)
        return expanded

    def fmacroliteral(self, tok):
        ret = str(tok)
        return ret

    def macro_literal(self, tok):
        ret = str(tok)
        return ret
    
    def MACRO_LITERAL(self, tok):
        ret = str(tok)
        return ret

    def ftransformer(self, *children):
        # has terminals (but! is a modifier)
        digits = ''.join(t for t in children if t.type == 'DIGIT')
        number = int(digits) if digits else None
        if number == 0:
            print('Ftransformer not allowed to be 0')
            print(children)
            raise Exception('Ftransformer: 0 is not an allowed number for a transformer')
        reverse = any(t.type == 'REVERSE' for t in children)
        return (number, reverse)

    def fescape(self, tok):
        # has one terminal
        match tok:
            case r'%%':
                return '%'
            case '%_':
                return ' '
            case '%-':
                return '%20' # URL-encoded space
            case _:
                print('Unknown value on fescape')
                print(tok)
                raise Exception('Unknown fescape value' + tok)

    def fmacroletter(self, tok) -> str: # children -> token
        # has one terminal
        match tok:
            # slodiphcrtv
            case 's':
                return self.s
            case 'l':
                return self.l
            case 'o':
                return self.o
            case 'd':
                return self.d
            case 'i':
                return self.i
            case 'p':
                self.dns_lookups = 1
                return self.p
            case 'h':
                return self.h
            case 'v':
                return self.v
            case 'c':
                if not self.is_exp:
                    raise Exception('V macro expansion attempt outside of explaination')
                return self.c
            case 'r':
                if not self.is_exp:
                    raise Exception('R macro expansion attempt outside of explaination')
                return self.r
            case 't':
                if not self.is_exp:
                    raise Exception('T macro expansion attempt outside of explaination')
                return self.t
            case _:
                print('Unknown value on fmacroletter')
                print(tok)
                raise Exception('Unknown fmacroletter value' + tok)

