# Part of Odoo. See LICENSE file for full copyright and licensing details.
import re

from collections import OrderedDict

from odoo import models
from odoo.http import request
from odoo.addons.base.models.ir_qweb import keep_query
from odoo.addons.website.tools import add_form_signature


re_background_image = re.compile(r"(background-image\s*:\s*url\(\s*['\"]?\s*)([^)'\"]+)")
re_translate_span = re.compile(r'<span.+?data-oe-translation-source-sha.+?>(.+?)</span>')


class IrQweb(models.AbstractModel):
    """ IrQweb object for rendering stuff in the website context """

    _inherit = 'ir.qweb'

    URL_ATTRS = {
        'form': 'action',
        'a': 'href',
        'link': 'href',
        'script': 'src',
        'img': 'src',
    }

    def _prepare_environment(self, values):
        irQweb = super()._prepare_environment(values)
        page = values.get('main_object')
        if page and page._name == 'website.page':
            # pages are not routes: url_localized can't translate their URL
            url_localized = values['url_localized']

            def page_url_localized(url=None, lang_code=None, **kwargs):
                if not url:
                    qs = keep_query()
                    url = page.with_context(lang=lang_code or request.lang.code, prefetch_langs=True).url
                    url += f'?{qs}' if qs else ''
                return url_localized(url, lang_code, **kwargs)

            values['url_localized'] = page_url_localized
        return irQweb

    def _compile_root(self, element, compile_context):
        # Removes the attributes used by the "/website/snippet/filter_templates"
        # controller and used only to be filtered without using irQweb rendering
        if not self._is_static_node(element, compile_context):
            for data_filter in [
                    'data-number-of-elements', 'data-number-of-elements-sm',
                    'data-number-of-elements-fetch', 'data-row-per-slide',
                    'data-arrow-position', 'data-extra-classes',
                    'data-extra-snippet-classes', 'data-container-classes',
                    'data-content-classes', 'data-column-classes', 'data-thumb',
                ]:
                element.attrib.pop(data_filter, None)
        return super()._compile_root(element, compile_context)

    def _get_template(self, template):
        element, document, ref = super()._get_template(template)
        if self.env.context.get('website_id'):
            add_form_signature(element, self.sudo().env)
        return element, document, ref

    # assume cache will be invalidated by third party on write to ir.ui.view
    def _get_template_cache_keys(self):
        """ Return the list of context keys to use for caching ``_compile``. """
        return super()._get_template_cache_keys() + ['website_id', 'cookies_allowed']

    def _pre_processing_att(self, attrib):
        self._copy_translate_attributes(attrib)
        super()._pre_processing_att(attrib)

    def _copy_translate_attributes(self, atts):
        """
        In translation mode, store `***.translate` attributes into a sibling
        attribute `data-oe-translate-***`. This is necessary for attributes that
        expect a value in a specific format (e.g. `src` which needs a URL) and
        cannot keep the translation span (see `translate_func`) in the HTML
        output. Other attributes can also take advantage of it.
        """
        if self.env.website and self.env.context.get('edit_translations'):
            for att, value in list(atts.items()):
                if att.endswith('.translate'):
                    match = re.search(re_translate_span, value)
                    if match:
                        atts['data-oe-translate-{}'.format(att.removesuffix('.translate'))] = value
                        atts[att] = match.group(1)

    def _is_post_processing_att_needed(self, tagName, static_atts, dynamic_atts):
        # The attributes are modified by `_post_process_website_att` when they
        # hold a URL (rewritten for the language, the routing and the CDN), on
        # images (lazy loading), on iframes and scripts, and on the containers
        # of iframes (third-party trackers). The dynamic style and classes are
        # only considered when their source mentions a background image or one
        # of these containers.
        if super()._is_post_processing_att_needed(tagName, static_atts, dynamic_atts):
            return True
        if tagName in ('img', 'iframe', 'script'):
            return True
        if url_attribute := self.URL_ATTRS.get(tagName):
            names = static_atts.keys() | dynamic_atts.keys()
            if url_attribute in names or f'data-{url_attribute}' in names:
                return True
        styles = (static_atts.get('style'), dynamic_atts.get('style'))
        if any(style and 'background' in style for style in styles):
            return True
        classes = (static_atts.get('class'), dynamic_atts.get('class'))
        if any(classes):
            containers = self.env['website']._get_blocked_iframe_containers_classes()
            if any(source and any(container in source for container in containers) for source in classes):
                return True
        return False

    def _post_processing_att(self, tagName, atts):
        if atts.get('data-no-post-process'):
            return atts

        atts = super()._post_processing_att(tagName, atts)

        website = self.env.website
        if website and tagName == 'img' and 'loading' not in atts:
            atts['loading'] = 'lazy'  # default is auto

        if self.env.context.get('inherit_branding') or self.env.context.get('rendering_bundle') or \
           self.env.context.get('edit_translations') or self.env.context.get('debug') or (request and request.session.debug):
            return atts

        if not website:
            return atts

        if website._should_remove_third_party_trackers():
            website._remove_third_party_trackers(tagName, atts, ['domains', 'classes'])

        name = self.URL_ATTRS.get(tagName)
        if request:
            value = atts.get(name) if name else None
            if value not in (None, False, ()):
                atts[name] = self.env['ir.http']._url_for(str(value))

            # Adapt background-image URL in the same way as image src.
            atts = self._adapt_style_background_image(atts, self.env['ir.http']._url_for)

        if not website.cdn_activated:
            return atts

        data_name = f'data-{name}'
        if name and (name in atts or data_name in atts):
            atts = OrderedDict(atts)
            if name in atts and atts[name] not in (False, None, ()):
                atts[name] = website.get_cdn_url(atts[name])
            if data_name in atts and atts[data_name] not in (False, None, ()):
                atts[data_name] = website.get_cdn_url(atts[data_name])
        if tagName == 'img' and atts.get('srcset'):
            atts = OrderedDict(atts)
            candidates = []
            for candidate in re.split(r',\s+', str(atts['srcset']).strip()):
                if not candidate:
                    continue
                url, *descriptors = candidate.split()
                candidates.append(' '.join([website.get_cdn_url(url), *descriptors]))
            atts['srcset'] = ', '.join(candidates)
        atts = self._adapt_style_background_image(atts, website.get_cdn_url)

        return atts

    def _adapt_style_background_image(self, atts, url_adapter):
        if isinstance(atts.get('style'), str) and 'background-image' in atts['style']:
            atts['style'] = re_background_image.sub(lambda m: '%s%s' % (m[1], url_adapter(m[2])), atts['style'])
        return atts
