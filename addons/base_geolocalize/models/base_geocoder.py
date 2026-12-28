# Part of Odoo. See LICENSE file for full copyright and licensing details.
import logging
import math
import time

from odoo import api, fields, models, modules, tools, _
from odoo.exceptions import UserError
from odoo.http import request


_logger = logging.getLogger(__name__)

EARTH_RADIUS_KM = 6371
KM_PER_MILE = 1.60934


def get_google_map_api_key(env):
    return env['ir.config_parameter'].sudo().get_str('base_geolocalize.google_map_api_key')


class GeoCodingError(UserError):
    """ Fail to query the geolocation provider (server not reached, timeout,
    refused request, unexpected answer...). """


class BaseGeo_Provider(models.Model):
    _name = 'base.geo_provider'
    _description = "Geo Provider"

    tech_name = fields.Char(string="Technical Name")
    name = fields.Char()


class BaseGeocoder(models.AbstractModel):
    """
    Abstract class used to call Geolocalization API and convert addresses
    into GPS coordinates.
    """
    _name = 'base.geocoder'
    _description = "Geo Coder"

    @api.model
    def _get_provider(self):
        prov_id = self.env['ir.config_parameter'].sudo().get_int('base_geolocalize.geo_provider')
        if prov_id:
            provider = self.env['base.geo_provider'].browse(int(prov_id))
        if not prov_id or not provider.exists():
            provider = self.env['base.geo_provider'].search([], limit=1)
        return provider

    @api.model
    def _get_distance(self, lat1, lon1, lat2, lon2):
        """ Return the straight-line distance between two points, using the Haversine formula.

        See https://en.wikipedia.org/wiki/Haversine_formula.

        :param float lat1: The latitude of the first point, in degrees.
        :param float lon1: The longitude of the first point, in degrees.
        :param float lat2: The latitude of the second point, in degrees.
        :param float lon2: The longitude of the second point, in degrees.
        :return: The distance in km.
        :rtype: float
        """
        dlat = math.radians(lat2 - lat1)
        dlon = math.radians(lon2 - lon1)
        arcsin = min(
            1.0,
            math.sin(dlat / 2) ** 2
            + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2,
        )
        return 2 * EARTH_RADIUS_KM * math.atan2(math.sqrt(arcsin), math.sqrt(1 - arcsin))

    @api.model
    def geo_query_address(self, street=None, zip=None, city=None, state=None, country=None):
        """ Converts address fields into a valid string for querying
        geolocation APIs.
        :param street: street address
        :param zip: zip code
        :param city: city
        :param state: state
        :param country: country
        :return: formatted string
        """
        provider = self._get_provider().tech_name
        if hasattr(self, '_geo_query_address_' + provider):
            # Makes the transformation defined for provider
            return getattr(self, '_geo_query_address_' + provider)(street, zip, city, state, country)
        else:
            # By default, join the non-empty parameters
            return self._geo_query_address_default(street=street, zip=zip, city=city, state=state, country=country)

    @api.model
    def geo_find(self, addr, **kw):
        """Use a location provider API to convert an address string into a latitude, longitude tuple.
        Here we use Openstreetmap Nominatim by default.
        :param addr: Address string passed to API
        :return: (latitude, longitude) or None if not found
        :raise GeoCodingError: if the provider could not be queried
        """
        provider = self._get_provider().tech_name
        service = getattr(self, '_call_' + provider, None)
        if not service:
            raise UserError(_('Provider %s is not implemented for geolocation service.', provider))
        return service(addr, **kw)

    @api.model
    def _call_openstreetmap(self, addr, **kw):
        """
        Use Openstreemap Nominatim service to retrieve location
        :return: (latitude, longitude) or None if not found
        """
        if not addr:
            _logger.info('invalid address given')
            return None
        time.sleep(15 if self.env.context.get('cron_id') else 1)
        import requests  # noqa: PLC0415
        url = 'https://nominatim.openstreetmap.org/search'
        try:
            headers = {'User-Agent': 'Odoo (http://www.odoo.com/contactus)'}
            response = requests.get(url, headers=headers, params={'format': 'json', 'q': addr}, timeout=10)
            _logger.info('openstreetmap nominatim service called')
            if response.status_code != 200:
                _logger.warning('Request to openstreetmap failed.\nCode: %s\nContent: %s', response.status_code, response.content)
            response.raise_for_status()
            result = response.json()
            if not result:
                return None
            geo = result[0]
            return float(geo['lat']), float(geo['lon'])
        except Exception as e:  # noqa: BLE001
            self._raise_query_error(e)

    @api.model
    def _call_openstreetmap_reverse(self, lat, lon):
        """
        Use Openstreemap Nominatim service to retrieve location from latitude and longitude
        :param lat: Latitude
        :param lon: Longitude
        :return: Address string or None if not found

        """
        if not (lat and lon):
            _logger.info("invalid latitude or longitude given")
            return None
        if tools.config['test_enable'] or modules.module.current_test:
            raise UserError(_("OpenStreetMap calls disabled in testing environment."))
        time.sleep(15 if self.env.context.get('cron_id') else 1)
        import requests  # noqa: PLC0415
        try:
            headers = {"User-Agent": "Odoo (http://www.odoo.com/contactus)"}
            response = requests.get(
                "https://nominatim.openstreetmap.org/reverse",
                headers=headers,
                params={"format": "json", "lat": lat, "lon": lon},
                timeout=10,
            )
            _logger.info("openstreetmap nominatim service called")
            if response.status_code != 200:
                _logger.warning(
                    "Request to openstreetmap failed.\nCode: %s\nContent: %s",
                    response.status_code,
                    response.content,
                )
            result = response.json()
        except Exception as e:  # noqa: BLE001
            self._raise_query_error(e)
        return result

    @api.model
    def _call_googlemap(self, addr, **kw):
        """ Use google maps API. It won't work without a valid API key.
        :return: (latitude, longitude) or None if not found
        """
        apikey = get_google_map_api_key(self.env)
        if not apikey:
            raise UserError(_(
                "API key for GeoCoding (Places) required.\n"
                "Visit https://developers.google.com/maps/documentation/geocoding/get-api-key for more information."
            ))
        url = "https://maps.googleapis.com/maps/api/geocode/json"
        params = {'sensor': 'false', 'address': addr, 'key': apikey}
        if kw.get('force_country'):
            params['components'] = 'country:%s' % kw['force_country']
        import requests  # noqa: PLC0415
        try:
            response = requests.get(url, params, timeout=10)
            response.raise_for_status()
            result = response.json()
        except Exception as e:
            self._raise_query_error(e)

        try:
            if result['status'] == 'ZERO_RESULTS':
                return None
            if result['status'] != 'OK':
                _logger.debug('Invalid Gmaps call: %s - %s',
                              result['status'], result.get('error_message', ''))
                error_msg = _('Unable to geolocate, received the error:\n%(status)s %(message)s'
                              '\n\nGoogle made this a paid feature.\n'
                              'You should first enable billing on your Google account.\n'
                              'Then, go to Developer Console, and enable the APIs:\n'
                              'Geocoding, Maps Static, Maps Javascript.\n',
                              status=result['status'], message=result.get('error_message', ''))
                raise GeoCodingError(error_msg)
            geo = result['results'][0]['geometry']['location']
            return float(geo['lat']), float(geo['lng'])
        except (KeyError, ValueError, IndexError, TypeError) as e:
            _logger.debug('Unexpected Gmaps API answer %s', result)
            self._raise_query_error(e)

    @api.model
    def _call_googlemap_reverse(self, latitude, longitude):
        """ Use Google Maps Reverse Geocoding API to get address components from coordinates.
        :return: dict with address components or None
        """
        apikey = get_google_map_api_key(self.env)
        if not apikey:
            return None

        params = {'latlng': f"{latitude},{longitude}", 'key': apikey}

        import requests  # noqa: PLC0415
        try:
            result = requests.get("https://maps.googleapis.com/maps/api/geocode/json", params, timeout=10).json()
        except Exception as e:  # noqa: BLE001
            _logger.warning('Google Maps Reverse Geocoding query failed: %s', e)
            return None

        try:
            if result['status'] != 'OK':
                _logger.debug('Invalid Gmaps Reverse call: %s - %s',
                              result['status'], result.get('error_message', ''))
                return None
            return result['results'][0]['address_components']
        except (KeyError, ValueError, IndexError):
            _logger.debug('Unexpected Gmaps Reverse API answer %s', result.get('error_message', ''))
            return None

    @api.model
    def _geo_query_address_default(self, street=None, zip=None, city=None, state=None, country=None):
        address_list = [
            street,
            ("%s %s" % (zip or '', city or '')).strip(),
            state,
            country
        ]
        return ', '.join(filter(None, address_list))

    @api.model
    def _geo_query_address_googlemap(self, street=None, zip=None, city=None, state=None, country=None):
        # put country qualifier in front, otherwise GMap gives wrong# results
        #  e.g. 'Congo, Democratic Republic of the' =>  'Democratic Republic of the Congo'
        if country and ',' in country and (
                country.endswith(' of') or country.endswith(' of the')):
            country = '{1} {0}'.format(*country.split(',', 1))
        return self._geo_query_address_default(street=street, zip=zip, city=city, state=state, country=country)

    def _raise_query_error(self, error):
        import requests  # noqa: PLC0415
        if isinstance(error, requests.Timeout):
            reason = _("timeout")
        elif isinstance(error, requests.ConnectionError):
            reason = _("server not reached")
        elif isinstance(error, requests.HTTPError):
            reason = _("server answered with HTTP status %s", error.response.status_code)
        elif isinstance(error, (KeyError, ValueError, IndexError, TypeError)):
            reason = _("unexpected response format")
        else:
            reason = str(error)
        raise GeoCodingError(_('Error with geolocation server: %s', reason)) from error

    def _get_localisation(self, latitude, longitude):
        city = request.geoip.city.name
        country_code = request.geoip.country_code
        postcode = False
        # without a position, the address comes from the IP address alone
        has_position = latitude and longitude

        # Try Google Maps if API key exists
        if has_position and (gmaps_address_components := self._call_googlemap_reverse(latitude, longitude)):
            for component in gmaps_address_components:
                types = component.get('types', [])
                if 'locality' in types or 'sublocality' in types:
                    city = component.get('long_name')
                elif 'country' in types:
                    country_code = component.get('short_name')
                elif 'postal_code' in types:
                    postcode = component.get('long_name')

        # Fallback to OpenStreetMap
        if has_position and not (city and country_code):
            # for now, we use openstreetmap, if needed, we will add a setting like "partner geolocation" that let the
            # user decide wich provider to use to localise the partner.
            result = self._call_openstreetmap_reverse(latitude, longitude)
            if result and (address := result.get("address")):
                country_code = address.get("country_code")
                city = address.get("city_district") or address.get("town") or address.get("village") or address.get("city")
                postcode = address.get("postcode")

        country = self.env["res.country"].search([("code", "=", country_code.upper())], limit=1) if country_code else False

        res = postcode or ""
        if city:
            res += f" {city}" if res else city
        if country:
            res += f", {country.name}" if res else country.name

        return res or _("Unknown")
