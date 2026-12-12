from lark import Lark


# SPF_MACRO_GRAMMAR = r"""
# domain_spec     : macro_string domain_end                       -> fdomain_spec
# !domain_end     : "." toplabel "."? | macro_expand              # ! rule: keeps "."
# toplabel        : alphanum* ALPHA alphanum* | alphanum+ "-" (alphanum | "-")* alphanum
# alphanum        : ALPHA | DIGIT
# 
# // ABNF: *( macro-string / SP ). Flattened because macro_string can be empty, and a starred empty rule makes the parse infinitely ambiguous.
# // todo check: is that only valid with earley?
# explain_string  : (macro_expand | macro_literal | SP)*
# 
# # "(macro_string can absorb what domain_end needs), so it is not LALR(1)." -> is this fixable? can it be solved with the rest of the grammar.
# macro_string    : (macro_expand | macro_literal)*
# macro_expand    : expansion | escape                            -> fmacroexpand
# expansion       : "%{" macro_letter transformers delimiter* "}" -> fexpansion
# escape          : ESCAPE                                        -> fescape
# macro_literal   : MACRO_LITERAL
# macro_letter    : MACRO_LETTER                                  -> fmacroletter
# transformers    : DIGIT* REVERSE?                               -> ftransformer
# delimiter       : DELIMITER
# 
# ESCAPE          : "%%" | "%_" | "%-"
# MACRO_LITERAL   : /[\x21-\x24\x26-\x7e]/
# MACRO_LETTER    : /[slodiphcrtv]/i
# REVERSE         : "r"i
# DELIMITER       : /[.\-+,\/_=]/
# ALPHA           : /[A-Za-z]/
# DIGIT           : /[0-9]/
# SP              : " "
# """

COMBINED_GRAMMAR = r"""
record          : version terms SP*
version         : "v=spf1"

terms           : ( SP+ ( directive | modifier ) )*
directive       : qualifier? mechanism                              -> fdirective
!qualifier      : "+" | "-" | "?" | "~"                             -> fqualifier
# !qualifier enables calling qualifier (TODO remove fqualifier? make consistent?)
mechanism       : all | include | a | mx | ptr | ip4 | ip6 | exists
modifier        : redirect | explanation | unknown_modifier         -> fmodifier
name            : ALPHA (ALPHA | DIGIT | "-" | "_" | ".")*

all             : "all"i                                            -> fmec_all
include         : "include"i ":" domain_spec                        -> fmec_include
a               : "a"i [ ":" domain_spec ] dual_cidr_length?        -> fmec_a
mx              : "mx"i [ ":" domain_spec ] dual_cidr_length?       -> fmec_mx
ptr             : "ptr"i [ ":" domain_spec ]                        -> fmec_ptr
ip4             : "ip4"i ":" ip4_network ip4_cidr_length?           -> fmec_ip4
ip6             : "ip6"i ":" ip6_network ip6_cidr_length?           -> fmec_ip6
exists          : "exists"i ":" domain_spec                         -> fmec_exists

!ip4_cidr_length: "/" ("0" | NZDIGIT DIGIT?)        -> fip4cidrlength   # check max 32
!ip6_cidr_length: "/" ("0" | NZDIGIT DIGIT~0..2)    -> fip6cidrlength   # check max 128
dual_cidr_length: (ip4_cidr_length [ "/" ip6_cidr_length ]) | "/" ip6_cidr_length

!ip4_network    : (DIGIT~1..3 ".")~3 DIGIT~1..3     -> fip4network      # check validity as ip4 address
!ip6_network    : /[0-9a-f:]{2,}/                   -> fip6network      # check validity as ip6 address

redirect        : "redirect"i "=" domain_spec       -> fmod_redirect
explanation     : "exp"i "=" domain_spec            -> fmod_explaination
unknown_modifier.-1 : name "=" macro_string         -> fmod_unknown
# ^ ; where name is not any known modifier ; priority is lower for disambiguation (matches last)

domain_spec     : macro_string domain_end                       # -> fdomain_spec
!domain_end     : "." toplabel "."? | macro_expand              # ! rule: keeps "."
toplabel        : alphanum* ALPHA alphanum* | alphanum+ "-" (alphanum | "-")* alphanum
alphanum        : ALPHA | DIGIT

// ABNF: *( macro-string / SP ). Flattened because macro_string can be empty, and a starred empty rule makes the parse infinitely ambiguous.
explain_string  : (macro_expand | macro_literal | SP)*

macro_string    : (macro_expand | macro_literal)*
macro_expand    : expansion | escape                            -> fmacroexpand
expansion       : "%{" macro_letter transformers delimiter* "}" -> fexpansion
escape          : ESCAPE                                        -> fescape
!macro_literal   : MACRO_LITERAL
macro_letter    : MACRO_LETTER                                  -> fmacroletter
transformers    : DIGIT* REVERSE?                               -> ftransformer
delimiter       : DELIMITER

ESCAPE          : "%%" | "%_" | "%-"
MACRO_LITERAL   : /[\x21-\x24\x26-\x7e]/
MACRO_LETTER    : /[slodiphcrtv]/i
REVERSE         : "r"i
DELIMITER       : /[.\-+,\/_=]/
ALPHA           : /[A-Za-z]/
NZDIGIT         : /[1-9]/
DIGIT           : /[0-9]/
SP              : " "
"""
parser7208macro = Lark(
    # SPF_MACRO_GRAMMAR,
    COMBINED_GRAMMAR,
    # start=['domain_spec', 'explain_string'],
    start=['domain_spec'],
    parser='earley',
    # parser='lalr', # LARL requires significantly more legwork to function
)

parser7208record = Lark(
    COMBINED_GRAMMAR,
    start=['record'],
    parser='earley'
    # parser='lalr', # LARL requires significantly more legwork to function
)
