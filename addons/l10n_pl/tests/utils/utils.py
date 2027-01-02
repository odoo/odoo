import json
import requests.exceptions

from odoo import fields
from odoo.tools import file_open

# Load file content once for all tests
with file_open('l10n_pl/tests/utils/fake_response.json') as file:
    file_content = json.load(file)


class FakeResponse:
    def __init__(self, combinations):
        self.status_code, self.content = self._get_content(combinations)

    def _get_content(self, combinations):
        data = []
        for vat, account in combinations:
            content = file_content[f'{vat}:{account}']
            if content['status_code'] != 200:
                return content['status_code'], json.dumps(content['content']).encode()
            data.append(content['content'])

        return 200, json.dumps({'validity_date': str(fields.Date.today()), 'combinations': data}).encode()

    def raise_for_status(self):
        if self.status_code != 200:
            # Mirror requests: HTTPError carries the Response so the error body
            # (IAP code/message) stays reachable through ``err.response``.
            raise requests.exceptions.HTTPError(response=self)

    def json(self):
        return json.loads(self.content.decode())
