# Part of Odoo. See LICENSE file for full copyright and licensing details.
# ----------------------------------------------------------
# ir_http modular http routing
# ----------------------------------------------------------
import hashlib
import json
import logging
import os
import re
import threading
import time
import typing
import unicodedata

from urllib3.exceptions import LocationParseError
from urllib3.util import parse_url
import werkzeug.exceptions
import werkzeug.routing
import werkzeug.utils
from werkzeug.datastructures import WWWAuthenticate
from werkzeug.exceptions import Unauthorized

try:
    from werkzeug.routing import NumberConverter
except ImportError:
    from werkzeug.routing.converters import NumberConverter  # moved in werkzeug 2.2.2

# optional python-slugify import (https://github.com/un33k/python-slugify)
try:
    import slugify as slugify_lib
except ImportError:
    slugify_lib = None

import odoo
from odoo import api, models
from odoo.api import SUPERUSER_ID
from odoo.exceptions import AccessDenied
from odoo.http import Response, request
from odoo.http.dispatcher import SAFE_HTTP_METHODS
from odoo.http.requestlib import is_cors_preflight
from odoo.http.routing_map import ROUTING_KEYS
from odoo.http.session import (
    check,
    CheckIdentityException,
    SessionExpiredException,
    get_device,
    get_session_max_inactivity,
    session_store,
)
from odoo.tools.json import json_default
from odoo.tools.misc import get_lang, submap
from odoo.tools.translate import code_translations

_logger = logging.getLogger(__name__)

# see also mimetypes module: https://docs.python.org/3/library/mimetypes.html and odoo.tools.mimetypes
EXTENSION_TO_WEB_MIMETYPES = {
    '.css': 'text/css',
    '.less': 'text/less',
    '.scss': 'text/scss',
    '.js': 'text/javascript',
    '.xml': 'text/xml',
    '.csv': 'text/csv',
    '.html': 'text/html',
}


class AuthRequirements(typing.TypedDict, total=False):
    logout: bool
    """True if a full login is required."""

    check_identity: bool
    """True if an identity check is required."""

    mfa: bool
    """True if multi-factor authentication is required."""

    first_fa_method: str
    """
    Previously used first-factor authentication method.
    Used to avoid reusing the same method as a second factor.
    """

    fingerprint_check: bool
    """
    True if re-authentication can be fully completed
    using the device fingerprint alone.
    """

    log_reason: str
    """Message to be logged if ``logout`` or ``check_identity`` is ``True``."""


class CheckIdentityResult(typing.TypedDict, total=False):
    auth_methods: list[str]
    """
    List of available authentication methods.
    Present when no credential is provided, or when an additional
    authentication factor is required.
    """

    mfa: bool
    """True if a second authentication factor is required."""


class RequestUID:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class ModelConverter(werkzeug.routing.BaseConverter):
    regex = r'[0-9]+'

    def __init__(self, url_map, model=False):
        super().__init__(url_map)
        self.model = model

    def to_python(self, value: str) -> models.BaseModel:
        uid = RequestUID(value=value, converter=self)
        env = api.Environment(request.env.cr, uid, request.env.context)
        unslug = env['ir.http']._unslug
        return env[self.model].browse(unslug(value)[1])

    def to_url(self, value: models.BaseModel) -> str:
        return value.env['ir.http']._slug(value)


class ModelsConverter(werkzeug.routing.BaseConverter):
    regex = r'[0-9,]+'

    def __init__(self, url_map, model=False):
        super().__init__(url_map)
        self.model = model

    def to_python(self, value: str) -> models.BaseModel:
        uid = RequestUID(value=value, converter=self)
        env = api.Environment(request.env.cr, uid, request.env.context)
        return env[self.model].browse(int(v) for v in value.split(','))

    def to_url(self, value: models.BaseModel) -> str:
        return ",".join(map(str, value.ids))


class SignedIntConverter(NumberConverter):
    regex = r'-?\d+'
    num_convert = int


class LazyCompiledBuilder:
    def __init__(self, rule, _compile_builder, append_unknown):
        self.rule = rule
        self._callable = None
        self._compile_builder = _compile_builder
        self._append_unknown = append_unknown

    def __get__(self, *args):
        # Rule.compile will actually call
        #
        #   self._build = self._compile_builder(False).__get__(self, None)
        #   self._build_unknown = self._compile_builder(True).__get__(self, None)
        #
        # meaning the _build and _build unkown will contain _compile_builder().__get__(self, None).
        # This is why this override of __get__ is needed.
        return self

    def __call__(self, *args, **kwargs):
        if self._callable is None:
            self._callable = self._compile_builder(self._append_unknown).__get__(self.rule, None)
            del self.rule
            del self._compile_builder
            del self._append_unknown
        return self._callable(*args, **kwargs)


class FasterRule(werkzeug.routing.Rule):
    """
    _compile_builder is a major part of the routing map generation and rules
    are actually not build so often.
    This classe makes calls to _compile_builder lazy
    """
    def _compile_builder(self, append_unknown=True):
        return LazyCompiledBuilder(self, super()._compile_builder, append_unknown)


# Letters with a stroke have no decomposition: stripping the combining marks leaves
# them as they are. They get the usual transliteration of their language instead.
LETTERS_WITH_STROKE = str.maketrans({
    'Đ': 'D', 'đ': 'd',    # Vietnamese
    'Ħ': 'H', 'ħ': 'h',    # Maltese
    'Ł': 'L', 'ł': 'l',    # Polish
    'Ø': 'Oe', 'ø': 'oe',  # Danish, Norwegian
    'Ŧ': 'T', 'ŧ': 't',    # Northern Sámi
})


class IrHttp(models.AbstractModel):
    _name = 'ir.http'
    _description = "HTTP Routing"

    @classmethod
    def _is_valid_char(cls, ch: str) -> bool:
        """Returns True for any character allowed in a url"""
        return unicodedata.category(ch).startswith("M") or (re.match(r"\w", ch) and ch != '_')

    @classmethod
    def _slugify_one(cls, value: str, max_length: int | None = None) -> str:
        """ Transform a string to a slug that can be used in a url path.
            This method will first try to do the job with python-slugify if present.
            Otherwise, every character that is not a word character will be replaced
            by a dash '-', collapsing duplicates and removing boundary dashes.
            Example: ^h☺e$#!l(%l}o 你好& becomes h-e-l-l-o-你好
        """
        if slugify_lib:
            # There are 2 different libraries only python-slugify is supported
            try:
                return slugify_lib.slugify(value, max_length=max_length, allow_unicode=True)
            except TypeError:
                pass
        uni = unicodedata.normalize('NFKC', value)

        # Replace all non-word chars AND underscores with a single dash
        slug = ''.join(char if cls._is_valid_char(char) else '-' for char in uni).strip("-").lower()
        slug = re.sub(r'-+', '-', slug)
        return slug[:max_length]

    @classmethod
    def _slugify(cls, value: str, max_length: int | None = None, path: bool = False) -> str:
        if not path:
            return cls._slugify_one(value, max_length=max_length)

        res = []
        for u in value.split('/'):
            s = cls._slugify_one(u, max_length=max_length)
            if s:
                res.append(s)
        # check if supported extension
        path_no_ext, ext = os.path.splitext(value)
        if ext in EXTENSION_TO_WEB_MIMETYPES:
            res[-1] = cls._slugify_one(path_no_ext) + ext
        return '/'.join(res)

    @classmethod
    def _slug(cls, value: models.BaseModel | tuple[int, str]) -> str:
        if isinstance(value, tuple):
            return str(value[0])
        return str(value.id)

    @classmethod
    def _unslug(cls, value: str) -> tuple[str | None, int] | tuple[None, None]:
        try:
            return None, int(value)
        except ValueError:
            return None, None

    # ------------------------------------------------------
    # Routing map
    # ------------------------------------------------------

    @classmethod
    def _get_converters(cls) -> dict[str, type]:
        return {'model': ModelConverter, 'models': ModelsConverter, 'int': SignedIntConverter}

    @classmethod
    def _match(cls, path_info):
        rule, args = request.env['ir.http'].routing_map().bind_to_environ(request.httprequest.environ).match(path_info=path_info, return_rule=True)
        return rule, args

    @api.model
    @api.ormcache('domain_name')
    def _get_host_id_from_domain(self, domain_name):
        """Get the website that matches domain_name.

        First find the website for which the configured ``domain`` (after
        ignoring a potential scheme) is equal to the given
        ``domain_name``. If a match is found, return it immediately.

        If there is no website found for the given ``domain_name``, either
        fallback to the first found website (no matter its ``domain``).

        :param str domain_name: An URL (e.g. ``http://example.com:80/``)
            from which the domain is extracted, or a domain name (e.g.
            ``example.com``, possibly with a port) directly.

        :returns: The ID of the first website that matched the domain,
            falling back on the website with lowest ``(sequence, id)``.
        """
        #    http://example.com:8042/over/there?name=ferret#nose
        #     \_/   \_________/ \__/\_________/ \_________/ \__/
        #      |         |       |       |           |        |
        #   scheme      host   port    path       query   fragment
        #            \_____________/
        #                  |
        #               netloc
        #
        # http://localhost:8080/hẞello => http://localhost/hẞello

        def _filter_domain(website, domain_name, ignore_port=False):
            """Ignore ``scheme`` from the ``domain``, just match the ``netloc``
            which is host:port in the version of ``parse_url`` we use."""
            try:
                url1 = parse_url(website.domain if '://' in str(website.domain) else f'//{website.domain}')
                url2 = parse_url(domain_name if '://' in str(domain_name) else f'//{domain_name}')
            except LocationParseError:
                # If a domain name is invalid, don't match with anything
                return False
            if ignore_port:
                return url1.host == url2.host
            return url1.netloc == url2.netloc

        Website = self.env['website'].sudo()
        existings = Website.get_all().sorted(lambda w: (w.sequence, w.id))

        # Filter for the exact domain (to filter out potential subdomains) due
        # to the use of ilike.
        # ``domain_name` could be an empty string, in that case multiple website
        # without a domain will be returned
        return (
            existings.filtered(lambda w: _filter_domain(w, domain_name))
            # If there is no domain matching for the given port, ignore the port.
            or existings.filtered(lambda w: _filter_domain(w, domain_name, ignore_port=True))
            # default to any
            or existings
        )[:1].id

    @classmethod
    def _get_public_users(cls):
        return [request.env['ir.model.data']._xmlid_to_res_model_res_id('base.public_user')[1]]

    @classmethod
    def _auth_method_bearer(cls, routing: dict):
        headers = request.httprequest.headers

        def get_http_authorization_bearer_token():
            # werkzeug<2.3 doesn't expose `authorization.token` (for bearer authentication)
            # check header directly
            header = headers.get("Authorization")
            if header and (m := re.match(r"^bearer\s+(.+)$", header, re.IGNORECASE)):
                return m.group(1)
            return None

        def check_sec_headers():
            """Protection against CSRF attacks.
            Modern browsers automatically add Sec- headers that we can check to protect against CSRF.
            https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Sec-Fetch-User
            """
            return (
                headers.get("Sec-Fetch-Dest") == "document"
                and headers.get("Sec-Fetch-Mode") == "navigate"
                and headers.get("Sec-Fetch-Site") in ('none', 'same-origin')
                and headers.get("Sec-Fetch-User") == "?1"
            )

        if token := get_http_authorization_bearer_token():
            # 'rpc' scope does not really exist, we basically require a global key (scope NULL)
            uid = request.env['res.users.apikeys']._check_credentials(scope=routing['bearer_scope'], key=token)
            if not uid:
                e = "Invalid apikey"
                raise Unauthorized(e, www_authenticate=WWWAuthenticate('bearer'))
            if request.env.uid and request.env.uid != uid:
                e = "Session user does not match the used apikey."
                raise AccessDenied(e)
            request.update_env(user=uid)
            request.session.can_save = False  # stateless
            threading.current_thread().req_ident = ('bearer', token[:8])
        elif not request.env.uid:
            e = "User not authenticated, use an API Key with a Bearer Authorization header."
            raise Unauthorized(e, www_authenticate=WWWAuthenticate('bearer'))
        elif not check_sec_headers():
            e = 'Missing "Authorization" or Sec-headers for interactive usage.'
            raise werkzeug.exceptions.Unauthorized(e, www_authenticate=WWWAuthenticate('bearer'))
        cls._authenticate_explicit(dict(routing, auth='user'))

    @classmethod
    def _auth_method_user(cls, routing: dict):
        if request.env.uid in [None] + cls._get_public_users():
            e = "user is not connected"
            raise SessionExpiredException(e)

    @classmethod
    def _auth_method_none(cls, routing: dict):
        request.env = api.Environment(request.env.cr, None, request.env.context)
        request.env.transaction.default_env = request.env

    @classmethod
    def _auth_method_public(cls, routing: dict):
        if request.env.uid is None:
            public_user = request.env.ref('base.public_user')
            request.update_env(user=public_user.id)

    @classmethod
    def _authenticate(cls, endpoint):
        routing = dict(endpoint.routing, auth='none') if is_cors_preflight(request, endpoint) else endpoint.routing
        cls._authenticate_explicit(routing)

    @classmethod
    def _authenticate_explicit(cls, routing: dict):
        session_expired_exc = None
        try:
            if request.session.uid is not None:
                # website_id listed here, not overridable on purpose.
                safe_context = submap(request.env.context, ('lang', 'tz', 'website_id'))
                try:
                    check(request.session, request)
                except SessionExpiredException as exc:
                    session_expired_exc = exc  # save the traceback
                    safe_context.update(request.session.context)
                    request.env = api.Environment(request.env.cr, None, safe_context)
            getattr(cls, f'_auth_method_{routing['auth']}')(routing)
        except SessionExpiredException as exc:
            if session_expired_exc:
                raise exc from session_expired_exc
            raise
        except (AccessDenied, werkzeug.exceptions.HTTPException):
            raise
        except Exception:  # noqa: BLE001
            _logger.warning("Exception during request Authentication.", exc_info=True)
            raise AccessDenied()

        if (
            routing['auth'] == 'user'
            and request.session.uid is not None
            and (must_check_identity := cls._must_check_identity())
        ):
            log_reason = must_check_identity.get('log_reason')
            if must_check_identity.get('logout'):
                if log_reason:
                    _logger.info("User %r (uid: %s): %s", request.session.login, request.session.uid, log_reason)
                raise SessionExpiredException(f'User {request.session.uid} needs to login again')
            if must_check_identity.get('check_identity') and routing.get('check_identity', True):
                if log_reason:
                    _logger.info("User %r (uid: %s): %s", request.session.login, request.session.uid, log_reason)
                raise CheckIdentityException(f'User {request.session.uid} needs to confirm his identity')

    @classmethod
    def _geoip_resolve(cls):
        return request._geoip_resolve()

    @classmethod
    def _sanitize_cookies(cls, cookies):
        pass

    @classmethod
    def _pre_dispatch(cls, rule, args):
        ICP = request.env['ir.config_parameter'].with_user(SUPERUSER_ID)

        # Change the default database-wide 128MiB upload limit on the
        # ICP value. Do it before calling http's generic pre_dispatch
        # so that the per-route limit @route(..., max_content_length=x)
        # takes over.
        request.httprequest.max_content_length = ICP.get_int(
            'web.max_file_upload_size',
            request.httprequest.max_content_length
        )

        request.dispatcher.pre_dispatch(rule, args)

        # verify the default language set in the context is valid,
        # otherwise fallback on the company lang, english or the first
        # lang installed
        env = request.env if request.env.uid else request.env['base'].with_user(SUPERUSER_ID).env
        request.update_context(lang=get_lang(env).code)

        # Replace uid and lang placeholder by the current request.env.uid and request.env.lang
        # before checking the access.
        for key, val in list(args.items()):
            if not isinstance(val, models.BaseModel):
                continue

            args[key] = val.with_env(request.env)

        for key, val in list(args.items()):
            if not isinstance(val, models.BaseModel):
                continue

            try:
                # explicitly crash now, instead of crashing later
                args[key].check_access('read')
            except (odoo.exceptions.AccessError, odoo.exceptions.MissingError) as e:
                # custom behavior in case a record is not accessible / has been removed
                if handle_error := rule.endpoint.routing.get('handle_params_access_error'):
                    if response := handle_error(e, **args):
                        werkzeug.exceptions.abort(response)
                if request.env.user.is_public or isinstance(e, odoo.exceptions.MissingError):
                    raise werkzeug.exceptions.NotFound() from e
                raise

    @classmethod
    def _dispatch(cls, endpoint):
        # Verify the captcha in case it was set on @http.route
        # https://httpwg.org/specs/rfc9110.html#safe.methods
        captcha = endpoint.routing.get('captcha')
        if captcha and request.httprequest.method not in SAFE_HTTP_METHODS:
            request.env['ir.http']._verify_request_recaptcha_token(captcha)
        result = endpoint(**request.params)
        if isinstance(result, Response) and result.is_qweb:
            result.flatten()
        return result

    @classmethod
    def _post_dispatch(cls, response):
        request.dispatcher.post_dispatch(response)

    @classmethod
    def _post_logout(cls):
        pass

    @classmethod
    def _handle_error(cls, exception):
        return request.dispatcher.handle_error(exception)

    @classmethod
    def _serve_fallback(cls):
        model = request.env['ir.attachment']
        attach = model.sudo()._get_serve_attachment(request.httprequest.path)
        if attach and (attach.store_fname or attach.db_datas):
            return attach._to_http_stream().get_response()
        return None

    @classmethod
    def _redirect(cls, location, code=303):
        return werkzeug.utils.redirect(location, code=code, Response=Response)

    def _generate_routing_rules(self, modules, converters):
        from odoo.http.routing_map import _generate_routing_rules  # noqa: PLC0415
        return _generate_routing_rules(modules, False, converters)

    @api.ormcache('key', cache='routing')
    def routing_map(self, key=None):
        _logger.info("Generating routing map for key %s", key)
        registry = self.env.registry
        installed = registry._init_modules.union(odoo.tools.config['server_wide_modules'])
        mods = sorted(installed)
        # Note : when routing map is generated, we put it on the class `cls`
        # to make it available for all instance. Since `env` create an new instance
        # of the model, each instance will regenared its own routing map and thus
        # regenerate its EndPoint. The routing map should be static.
        routing_map = werkzeug.routing.Map(strict_slashes=False, converters=self._get_converters())
        for url, endpoint in self._generate_routing_rules(mods, converters=self._get_converters()):
            routing = submap(endpoint.routing, ROUTING_KEYS)
            if routing['methods'] is not None and 'OPTIONS' not in routing['methods']:
                routing['methods'] = [*routing['methods'], 'OPTIONS']
            rule = FasterRule(url, endpoint=endpoint, **routing)
            rule.merge_slashes = False
            routing_map.add(rule)
        return routing_map

    @api.autovacuum
    def _gc_sessions(self):
        if os.getenv("ODOO_SKIP_GC_SESSIONS"):
            return
        session_store().vacuum(max_lifetime=get_session_max_inactivity(self.env))

    @api.model
    def _get_translations_for_webclient(self, modules, lang):
        if not lang:
            lang = self.env.context.get("lang")
        lang_data = self.env['res.lang'].sudo()._lang_get(lang)
        lang_params = {
            "name": lang_data.name,
            "code": lang_data.code,
            "direction": lang_data.direction,
            "date_format": lang_data.date_format,
            "time_format": lang_data.time_format,
            "grouping": lang_data.grouping,
            "decimal_point": lang_data.decimal_point,
            "thousands_sep": lang_data.thousands_sep,
            "week_start": int(lang_data.week_start),
        } if lang_data else None

        # Regional languages (ll_CC) must inherit/override their parent lang (ll), but this is
        # done server-side when the language is loaded, so we only need to load the user's lang.
        translations_per_module = {}
        for module in modules:
            translations_per_module[module] = code_translations.get_web_translations(module, lang)

        return translations_per_module, lang_params

    @api.model
    def _get_web_translations_modules(self):
        """ Return the modules whose translations are served to the web client
        when it doesn't ask for specific ones. """
        return self.env.registry._init_modules.union(odoo.tools.config['server_wide_modules'])

    @api.model
    def _get_web_translations_lang(self, lang):
        """ Return ``lang`` if it is an installed language, ``None`` otherwise.

        Normalize the language with this method before calling
        ``_get_web_translations_hash``, so that the hash served by the
        translations endpoints and the one precomputed in the session info
        are computed on the same language.
        """
        if lang and lang not in {code for code, _ in self.env['res.lang'].sudo().get_installed()}:
            return None
        return lang

    @api.model
    @api.ormcache('frozenset(modules)', 'lang')
    def _get_web_translations_hash(self, modules, lang):
        translations, lang_params = self._get_translations_for_webclient(modules, lang)
        translation_cache = {
            'lang_parameters': lang_params,
            'modules': translations,
            'lang': lang,
            'multi_lang': len(self.env['res.lang'].sudo().get_installed()) > 1,
        }
        if self.env.context.get('cache_translation_data'):
            # put in the transactional cache
            self.env.cr.cache['translation_data'] = translation_cache
        return hashlib.sha1(json.dumps(translation_cache, sort_keys=True, default=json_default).encode()).hexdigest()

    @api.model
    def _get_cached_web_translations_hash(self, modules, lang):
        """ Return the result of ``_get_web_translations_hash`` if it is in
        the ormcache, an empty string otherwise.

        Computing the hash requires building all the translations, which is
        too expensive to do while rendering a page. On a cold cache, the client
        gets no hash and asks the translations endpoint, which fills the cache.
        """
        return self._get_web_translations_hash.__cache__.get_value(self, modules, lang, cache_default='')

    @api.model
    def _is_allowed_cookie(self, cookie_type):
        return True if cookie_type == 'required' else bool(self.env.user)

    @api.model
    def _verify_request_recaptcha_token(self, action: str):
        return

    @classmethod
    def _must_check_identity(cls) -> AuthRequirements:
        """ Determine whether the current user session requires identity confirmation. """
        device = get_device(request.session, request)
        if device.get('trusted', False):
            return {}
        # If it is not an internal user or the feature is not activated, trust the device
        must_check_device = request.env['ir.config_parameter'].sudo().get_bool('base.session_check_device')
        if not request.env.user._is_internal() or not must_check_device:
            device['trusted'] = True
            request.session.is_dirty = True
            return {}
        # The current request is using an unknown device
        return {
            'check_identity': True,
            'mfa': True,
            'fingerprint_check': True,
        }

    @classmethod
    def _check_identity(cls, credential) -> CheckIdentityResult | None:
        """
        Verify the user's identity using the given credentials.
        Handles both single and multi-factor authentication flows depending on the
        current session state and configured timeout rules.

        :param dict credential: A dictionary containing authentication data. Must include
            a "type" key (e.g., "password", "totp", "webauthn"). If empty, the method
            returns the list of available authentication methods.
        :raises AccessDenied: if the credential type is not one of the user's enabled
            authentication methods, or if the credential itself is invalid.
        """
        user = request.env.user
        auth_methods = user._get_auth_methods()

        reauth_requirements = cls._must_check_identity()
        first_fa_method = reauth_requirements.get('first_fa_method')

        if not credential:
            if first_fa_method in auth_methods:
                auth_methods.remove(first_fa_method)
            return {
                'user_id': user.id,
                'login': user.login,
                'auth_methods': auth_methods,
                'fingerprint_check': reauth_requirements.get('fingerprint_check'),
            }

        if credential.get('type') not in auth_methods:
            raise AccessDenied()

        auth = user._check_credentials(credential, {"interactive": True})

        session = request.session

        if first_fa_method and first_fa_method != auth['auth_method']:  # User checked with the 2fa
            session.pop("identity-check-1fa")

        # User checked with the 1fa
        elif reauth_requirements.get('mfa') and auth['mfa'] != 'skip' and len(auth_methods) > 1:
            session['identity-check-1fa'] = (time.time(), credential['type'])
            auth_methods.remove(credential['type'])
            return {'mfa': True, 'auth_methods': auth_methods}

        # Use the same key as the one used for the `check_identity` wrapper
        session['identity-check-last'] = time.time()
        # Mark the current device as trusted
        device = get_device(session, request)
        device['trusted'] = True
        session.is_dirty = True

        return None
