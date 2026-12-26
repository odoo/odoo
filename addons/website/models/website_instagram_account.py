import logging
import time

import requests
from requests import RequestException

from odoo import api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

GRAPH_API_URL = 'https://graph.facebook.com/v27.0'


def _get_error_message(error):
    return "Meta is unreachable." if error.response is None else error.response.text


class WebsiteInstagramAccount(models.Model):
    """ Instagram professional account connected with a system-user access
    token of the Instagram API with Unified Login. The token gives access to
    the Instagram accounts selected when it was generated (one per token from
    the App Dashboard), and never expires by default.
    """
    _name = 'website.instagram.account'
    _description = "Instagram Account"

    name = fields.Char("Username", required=True, readonly=True)
    instagram_id = fields.Char("Instagram ID", required=True, readonly=True)
    access_token = fields.Char(required=True, groups=fields.NO_ACCESS)

    _instagram_id_unique = models.Constraint(
        'UNIQUE(instagram_id)',
        "This Instagram account is already connected.",
    )

    @api.model
    def connect(self, access_token):
        """ Connect the Instagram accounts shared with the given access token,
        or update their token if they are already connected.

        :return: the id of the first account.
        :raise UserError: if Meta does not accept the access token or is
            unreachable.
        """
        self.check_access('create')
        try:
            response = requests.get(f'{GRAPH_API_URL}/me/assigned_instagram_accounts', params={
                'access_token': access_token,
                'fields': 'id,username',
            }, timeout=5)
            response.raise_for_status()
        except RequestException as e:
            _logger.warning("Instagram account could not be connected: %s", _get_error_message(e))
            if e.response is None or e.response.status_code >= 500:
                raise UserError(self.env._("Meta is unreachable, try again later.")) from None
            raise UserError(self.env._("Meta did not accept this access token.")) from None
        instagram_accounts = response.json()['data']
        if not instagram_accounts:
            raise UserError(self.env._("No Instagram account is shared with this access token."))
        accounts_by_instagram_id = self.search([
            ('instagram_id', 'in', [instagram_account['id'] for instagram_account in instagram_accounts]),
        ]).grouped('instagram_id')
        account_ids = []
        for instagram_account in instagram_accounts:
            values = {'name': instagram_account['username'], 'access_token': access_token}
            if account := accounts_by_instagram_id.get(instagram_account['id']):
                account.sudo().write(values)
            else:
                account = self.sudo().create({**values, 'instagram_id': instagram_account['id']})
            account_ids.append(account.id)
        return account_ids[0]

    def _get_feed(self, limit):
        """ Return the `username` and `profile_picture_url` of the account, and
        its latest `posts`.
        """
        # Instagram media URLs are signed and expire: only reuse the fetched
        # feed during the current hour.
        feed = self._get_cached_feed(self.instagram_id, self.access_token, int(time.time() // 3600))
        return {**feed, 'posts': feed['posts'][:limit]}

    @api.ormcache('instagram_id', 'access_token', 'hour')
    def _get_cached_feed(self, instagram_id, access_token, hour):
        try:
            response = requests.get(f'{GRAPH_API_URL}/{instagram_id}', params={
                'access_token': access_token,
                'fields': (
                    'username,profile_picture_url,media.limit(16){'
                    'caption,comments_count,like_count,media_type,media_url,permalink,thumbnail_url}'
                ),
            }, timeout=5)
            response.raise_for_status()
        except RequestException as e:
            _logger.warning(
                "Feed of Instagram account %s could not be fetched: %s",
                self.name, _get_error_message(e),
            )
            return {'posts': ()}
        profile = response.json()
        return {
            'username': profile['username'],
            'profile_picture_url': profile.get('profile_picture_url'),
            'posts': tuple(
                {**post, 'image_url': image_url}
                for post in profile.get('media', {}).get('data', ())
                if (image_url := post.get('thumbnail_url') if post['media_type'] == 'VIDEO' else post.get('media_url'))
            ),
        }
