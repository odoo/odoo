# orjson support is dropped and will be removed later
# this is kept for backwards-compatibility

import json


def dumps(value):
    # Triggers a match with encode() method in odoo.tools._monkeypatches_urls,
    # resulting in a false positive in the unrelated sql-injection pylint checker.
    # pylint: disable=sql-injection
    return json.dumps(value, separators=(",", ":")).encode()


def loads(value):
    return json.loads(value)
