# Part of Odoo. See LICENSE file for full copyright and licensing details.
import re

from collections import OrderedDict

from lxml import etree

from odoo import models
from odoo.http import request

from odoo.addons.website.tools import sign_website_forms
from odoo.exceptions import AccessError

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
        if self.env.context.get('website_id') and not self.env.context.get('edit_translations'):
            # Sign the website forms once rendered, as their content can be
            # dynamic, e.g. the values set by their `data-for` element.
            for form in element.xpath('.//form[contains(@action, "/website/form/")]'):
                data_for = element.xpath('string(.//*[@data-for=$id]/@t-att-data-values)', id=form.get('id', '')) or 'None'
                # The element replacing the form takes its directives, to keep the `t-if` chains.
                wrapper = etree.Element('t', {key: form.attrib.pop(key) for key in ('t-foreach', 't-as', 't-if', 't-elif', 't-else') if key in form.attrib})
                wrapper.tail, form.tail = form.tail, None
                form.addprevious(wrapper)
                etree.SubElement(wrapper, 't', {'t-set': 'website_form_html'}).append(form)
                etree.SubElement(wrapper, 't', {'t-out': f"env['ir.qweb']._sign_website_forms(website_form_html, {data_for})"})
        return element, document, ref

    def _sign_website_forms(self, content, data_for):
        return sign_website_forms(str(content), self.sudo().env, data_for)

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

    def _post_processing_att(self, tagName, atts):
        if atts.get('data-no-post-process'):
            return atts

        atts = super()._post_processing_att(tagName, atts)

        website = self.env.website

        if website and tagName == 'img':
            if 'loading' not in atts:
                atts['loading'] = 'lazy'  # default is auto
            if len(dimensions := atts.get('data-img-dimensions', '').split(' ')) == 3:
                src, natural_width, natural_height = dimensions
                if src == atts.get('src'):
                    atts['width'] = natural_width
                    atts['height'] = natural_height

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
        atts = self._adapt_style_background_image(atts, website.get_cdn_url)

        return atts

    def _adapt_style_background_image(self, atts, url_adapter):
        if isinstance(atts.get('style'), str) and 'background-image' in atts['style']:
            atts['style'] = re_background_image.sub(lambda m: '%s%s' % (m[1], url_adapter(m[2])), atts['style'])
        return atts

    def _can_user_modify(self, record):
        try:
            self.env.website._check_user_can_modify(record)
        except AccessError:
            return False
        return True
