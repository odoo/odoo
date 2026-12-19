


# tests from RFC 7208 spec


from dns_spf_record_parser import SPFRecordInterpreter
from dns_spf_macro_parser import RFC7208MacroTransformer
from dns_spf_record_grammar import parser7208macro, parser7208record
from dns_spf_tools import make_check_host_context


def run_basic_larkparser_tests():
    # tests???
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
    context = make_check_host_context()
    transformer = context.macro_transformer
    transformer.init_expansion_params(
        domain=domain,
        ip=clientip4,
        sender=sender,
        HELO=sender,
        ctx=context,
        ptr_domain=clientptrdomain,
        is_exp=False,
    )
    for (expression, expected) in test_samples:
        tree = parser7208macro.parse(expression)
        result = transformer.transform(tree)
        if (result == expected):
            print('pass')
        else:
            print('FAIL TEST WITH EXPRESSION ' + expression + ' ; EXPECTED ' + expected + ' ; GOT INSTEAD:')
            print(result)
    
    # ip6 test
    transformer.init_expansion_params(
        domain=domain,
        ip=clientip6,
        sender=sender,
        HELO=sender,
        ctx=context,
        ptr_domain=clientptrdomain,
        is_exp=False,
    )
    test_samples = [
        (r'%{ir}.%{v}._spf.%{d2}',              '1.0.b.c.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.8.b.d.0.1.0.0.2.ip6._spf.example.com')
    ]
    for (expression, expected) in test_samples:
        tree = parser7208macro.parse(expression)
        result = transformer.transform(tree)
        if (result == expected):
            print('pass')
        else:
            print('FAIL TEST WITH EXPRESSION ' + expression + ' ; EXPECTED ' + expected + ' ; GOT INSTEAD:')
            print(result)

run_basic_larkparser_tests()

def spf_record_parsing_tests():
    records = [
        'v=spf1 mx/30 mx:example.org/30 -all',
        'v=spf1 a -all',
        'v=spf1 ip4:192.0.2.128/28 -all exp=dadadodo.example.com',
        'v=spf1 ptr -all',
    ]
    interpreter = SPFRecordInterpreter()
    for record in records:
        tree = parser7208record.parse(record)
        interpreter.visit(tree)
        directives = interpreter.directives
        for directive in directives:
            print(directive)

# spf_record_parsing_tests()

def spf_record_test():
    records = [
        'v=spf1 mx/30 mx:example.org/30 -all'
    ]
    interpreter = SPFRecordInterpreter()
    for record in records:
        tree = parser7208record.parse(record)
        interpreter.visit(tree)
        directives = interpreter.directives
        # sender, ip, host
        directives.check_host()
