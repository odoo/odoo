
from dns.name import Name
from dns.resolver import NXDOMAIN, Answer, NoAnswer
from dns.rdata import from_text as rdata_from_text
from dns.rrset import from_rdata_list as rrset_from_list
from dns.message import make_query, make_response

from odoo.addons.mail.tools.mail_server_checker.dns_spf_terms import SpfQualifier
from odoo.addons.mail.tools.mail_server_checker.dns_spf_parser_classes import parser7208macro
from odoo.addons.mail.tests import common
from unittest.mock import patch

# todo missing: AAAA, TXT(SPF), TXT(non-SPF)
    

class TestSpfParserCommon(common.MailCommon):
    @classmethod
    def setUpClass(cls):
        super(TestSpfParserCommon, cls).setUpClass()
        # replace with a patch directly on the resolver
        cls.patcher = patch.object(
            cls.env['mail.spf.check.host'].__class__,
            'resolve',
            lambda self, *args:  cls._fake_dns_resolve(cls, *args)
        )
        cls.patcher.start()
        cls.addClassCleanup(cls.patcher.stop)
        # cls.startClassPatcher(patch('dns.resolver.resolve', cls._fake_dns_resolve))
        # static records, unchanged across tests
        cls.FICTIVE_DNS_RECORDS = {
            'example.com.': [
                ['@',           'MX',       '10 mail-a.example.com.'],      # TODO check that mail-x is a valid form instead of mail-x.example.com?
                ['@',           'MX',       '20 mail-b.example.com.'],      # TODO check that mail-x is a valid form instead of mail-x.example.com?
                ['@',           'A',        '192.0.2.10'],
                ['@',           'A',        '192.0.2.11'],
                ['amy',         'A',        '192.0.2.65'],
                ['bob',         'A',        '192.0.2.66'],
                ['mail-a',      'A',        '192.0.2.129'],
                ['mail-b',      'A',        '192.0.2.130'],
                ['www',         'CNAME',    'example.com.'],
            ],
            'example.org.': [
                ['@',           'MX',       '10 mail-c.example.org.'],      # TODO check that mail-x is a valid form instead of mail-x.example.com?
                ['mail-c',      'A',        '192.0.2.140'],
            ],
            '2.0.192.in-addr.arpa.': [
                ['10',          'PTR',      'example.com.'],
                ['11',          'PTR',      'example.com.'],
                ['65',          'PTR',      'amy.example.com.'],
                ['66',          'PTR',      'bob.example.com.'],
                ['129',         'PTR',      'mail-a.example.com.'],
                ['130',         'PTR',      'mail-b.example.com.'],
                ['140',         'PTR',      'mail-c.example.org.'],
            ],
            '0.0.10.in-addr.arpa.': [
                [4,             'PTR',      'bob.example.com.'],
            ],
        }
        # per-test cache, shifts often
        cls.CHANGING_DNS_RECORDS = {}
        cls.interpreter = cls.env['mail.spf.check.host'].new()

    def test_larkparser_macros(self):
        # TODO missing in these:
        # EXP tests
        # Tests with multiple deliminators
        # Not enough IPv6 tests
        # in-addr vs ip6
        # sender and domain on different domains/hosts
        # Macro disallowed values (transformers with value 0...)
        sender = 'strong-bad@email.example.com'
        domain = 'email.example.com'
        clientip4 = '192.0.2.3'
        clientip6 = '2001:db8::cb01'
        clientptrdomain = 'mx.example.com'
        test_samples = [
            ('example.org',                         'example.org'),
            ('admin@example.com',                    'admin@example.com'),
            (r'%{s}',                               'strong-bad@email.example.com'),
            (r'%{o}',                               'email.example.com'),
            (r'%{d}',                               'email.example.com'),
            (r'%{d4}',                              'email.example.com'),
            (r'%{d3}',                              'email.example.com'),
            (r'%{d2}',                              'example.com'),
            (r'%{d1}',                              'com'),
            (r'%{dr}',                              'com.example.email'),
            (r'%{d2r}',                             'example.email'),
            (r'%{l}',                               'strong-bad'),
            (r'%{l-}',                              'strong.bad'),
            (r'%{lr}',                              'strong-bad'),
            (r'%{lr-}',                             'bad.strong'),
            (r'%{l1r-}',                            'strong'),
            (r'%{ir}.%{v}._spf.%{d2}',              '3.2.0.192.in-addr._spf.example.com'),
            (r'%{lr-}.lp._spf.%{d2}',               'bad.strong.lp._spf.example.com'),
            (r'%{lr-}.lp.%{ir}.%{v}._spf.%{d2}',    'bad.strong.lp.3.2.0.192.in-addr._spf.example.com'),
            (r'%{ir}.%{v}.%{l1r-}.lp._spf.%{d2}',   '3.2.0.192.in-addr.strong.lp._spf.example.com'),

            (r'%{d2}.trusted-domains.example.net',  'example.com.trusted-domains.example.net'),

            # IPv6:
            # (r'%{ir}.%{v}._spf.%{d2}',              '1.0.b.c.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.8.b.d.0.1.0.0.2.ip6._spf.example.com')
        ]
        self.interpreter.macro_transformer.init_expansion_params(
            domain=domain,
            ip=clientip4,
            sender=sender,
            HELO=sender,
            ctx=self.interpreter,
            ptr_domain=clientptrdomain,
            is_exp=False,
        )
        for (expression, expected) in test_samples:
            tree = parser7208macro.parse(expression)
            result = self.interpreter.macro_transformer.transform(tree)
            self.assertEqual(result, expected, f'expected equality for expression {expression}')
        
        # ip6 test
        self.interpreter.macro_transformer.init_expansion_params(
            domain=domain,
            ip=clientip6,
            sender=sender,
            HELO=sender,
            ctx=self.interpreter,
            ptr_domain=clientptrdomain,
            is_exp=False,
        )
        test_samples = [
            (r'%{ir}.%{v}._spf.%{d2}',              '1.0.b.c.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.8.b.d.0.1.0.0.2.ip6._spf.example.com')
        ]
        for (expression, expected) in test_samples:
            tree = parser7208macro.parse(expression)
            result = self.interpreter.macro_transformer.transform(tree)
            self.assertEqual(result, expected, f'expected equality for expression {expression}')

    def test_check_host(self):
        # self._set_fake_spf_record('example.com', '', '"v=spf1 +all"')
        # tests:
        # more ip6
        # mx ip6
        # softfail, neutral
        # empty SPF or no SPF
        # 10-limit reached
        # redirect mod
        # exp mod
        # something with dual-cidr-length with both an ip4 length and an ip6 length
        sender = 'admin@example.com'
        sender_domain = 'example.com'
        batch = [
            ('"v=spf1 +all"', '192.10.44.3', True),
            ('"v=spf1 a -all"', '192.0.2.10', True),
            ('"v=spf1 a -all"', '192.0.2.11', True),
            ('"v=spf1 a -all"', '192.0.2.12', False),
            ('"v=spf1 a:example.org -all"', '192.0.2.10', False), # Fails on this one: why??
            ('"v=spf1 a:example.org -all"', '192.0.2.65', False),
            ('"v=spf1 mx -all"', '192.0.2.129', True),
            ('"v=spf1 mx -all"', '192.0.2.130', True),
            ('"v=spf1 mx:example.org -all"', '192.0.2.140', True),
            ('"v=spf1 mx mx:example.org -all"', '192.0.2.129', True),
            ('"v=spf1 mx mx:example.org -all"', '192.0.2.130', True),
            ('"v=spf1 mx mx:example.org -all"', '192.0.2.140', True),
            ('"v=spf1 mx/30 mx:example.org/30 -all"', '192.0.2.129', True),
            ('"v=spf1 mx/30 mx:example.org/30 -all"', '192.0.2.136', False),
            ('"v=spf1 mx/30 mx:example.org/30 -all"', '192.0.2.143', True),
            ('"v=spf1 mx/30 mx:example.org/30 -all"', '192.0.2.158', False),
            ('"v=spf1 ptr -all"', '192.0.2.65', True),
            ('"v=spf1 ptr -all"', '192.0.2.140', False),
            ('"v=spf1 ptr -all"', '10.0.0.4', False),
            ('"v=spf1 ip4:192.0.2.128/28 -all"', '192.0.2.65', False),
            ('"v=spf1 ip4:192.0.2.128/28 -all"', '192.0.2.129', True),
        ]

        for spf_spec, ip, expected in batch:
            self._set_fake_dns_records([('example.com', '', 'TXT', spf_spec)])
            # todo move into check_host
            self.interpreter.reset()
            response, err = self.interpreter.check_host(sender_domain, ip, sender)
            if expected:
                self.assertEqual(response, SpfQualifier.PASS, f'Expected PASS for ip {ip} and spec {spf_spec}')
            else:
                self.assertEqual(response, SpfQualifier.FAIL, f'Expected FAIL for ip {ip} and spec {spf_spec}')

    def _fake_dns_resolve(self, query:Name|str, rdtype:str, in_global_limit:bool=True) -> Answer:
        """
        Simulate DNS response.
        """
        if isinstance(query, Name):
            query = query.to_text()
        if not query.endswith('.'):
            query += '.'
        rdtype = rdtype.upper()
        
        # Fetch the DNS host matching the domain, starting from the deepest subdomain name
        domain_dns_records = []
        right_domains = list(query.split('.'))
        left_domains = []
        while not domain_dns_records and right_domains:
            domain_dns_records = self.FICTIVE_DNS_RECORDS.get('.'.join(right_domains), []) + self.CHANGING_DNS_RECORDS.get('.'.join(right_domains), [])
            if not domain_dns_records:
                left_domains.append(right_domains.pop(0))
        if not right_domains:
            raise NXDOMAIN(f'DNS query name {query} does not exist')

        # once host has been found: find the records matching subdomain and rdtype
        left_value = '.'.join(left_domains) if left_domains else '@'
        matching_dns_records = [rec for rec in domain_dns_records if rec[0] == left_value and rec[1] == rdtype]
        rdatas = [rdata_from_text('IN', rdtype, rec[2]) for rec in matching_dns_records]
        if not rdatas:
            raise NoAnswer(f'DNS query name {query} has no records with type {rdtype}')

        # construct the response
        rrset = rrset_from_list(query, 1000, rdatas)
        response = make_response(
            make_query(query, rrset.rdtype, rrset.rdclass,)
        )
        response.find_rrset(response.answer, rrset.name, rrset.rdclass, rrset.rdtype, create=True).update(rrset)
        # response.answer.append(rrset)
        answer = Answer(rrset.name, rrset.rdtype, rrset.rdclass, response)
        return answer

    def _create_fake_dns_record(self, host:str, subdomain:str, rdtype:str, value:str):
        if not host.endswith('.'):
            host += '.'
        if not subdomain:
            subdomain = '@'
        self.CHANGING_DNS_RECORDS.setdefault(host, []).append([subdomain, rdtype, value])

    def _set_fake_dns_records(self, records):
        """[ ( host, subdomain, rdtype, value ), ... ]"""
        self.CHANGING_DNS_RECORDS.clear()
        for rec in records:
            self._create_fake_dns_record(*rec)

    def _set_fake_spf_record(self, host:str, subdomain:str, value:str):
        self._create_fake_dns_record(host, subdomain, 'TXT', value)