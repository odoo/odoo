# Part of Odoo. See LICENSE file for full copyright and licensing details.
import re
import json

from collections import OrderedDict
from datetime import timezone

from odoo import models
from odoo.http import request
from odoo.addons.website.tools import add_form_signature
from odoo.exceptions import AccessError
from odoo.tools.safe_eval import const_eval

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

    SRCSET_ATTRS = {
        'img': 'srcset',
        'link': 'imagesrcset',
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
        srcset_name = self.SRCSET_ATTRS.get(tagName)
        if atts.get(srcset_name):
            atts = OrderedDict(atts)
            candidates = []
            for candidate in re.split(r',\s+', str(atts[srcset_name]).strip()):
                if not candidate:
                    continue
                url, *descriptors = candidate.split()
                candidates.append(' '.join([website.get_cdn_url(url), *descriptors]))
            atts[srcset_name] = ', '.join(candidates)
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

    def _get_visibility_datetime_range(self, el):
        """ Return the visibility range of ``el`` as a tuple
        ``(visible_from, visible_until)`` of POSIX timestamps.
        Empty or not valid limit is None. """
        def parse(value):
            try:
                return int(value)
            except (TypeError, ValueError):
                return None
        return parse(el.get('data-visibility-from')), parse(el.get('data-visibility-until'))

    def _check_datetime_visibility(self, visible_from, visible_until):
        """ Return True if the current time is in the visibility range or when
        ``rendering_bundle`` or ``rendering_new_page_template`` is in context.
        The range includes ``visible_from`` and does not include
        ``visible_until``. A limit that is None does not apply. The limits are
        POSIX timestamps in seconds. The current time is extracted from
        cr.now() such that multiple checks in the same rendering process get
        the same time. """
        if self.env.context.get('rendering_bundle') or self.env.context.get('rendering_new_page_template'):
            # The view is a (custom) snippet not yet added to a page, or a page
            # template. Never drop out of range elements in this case.
            return True
        now = self.env.cr.now().replace(tzinfo=timezone.utc).timestamp()
        return (visible_from is None or visible_from <= now) and (visible_until is None or now < visible_until)

    def _prepare_environment(self, values):
        irQweb = super()._prepare_environment(values)
        values['check_datetime_visibility'] = self._check_datetime_visibility
        return irQweb

    def _compile_node(self, el, compile_context, level):
        """ Add a `t-if` that calls `check_datetime_visibility` to
        conditionally-visible nodes that have `data-visibility-from` and/or
        `data-visibility-until`. Thus, the node is not in the HTML document
        when the current time is out of range, and the visitor cannot see it in
        the page source. The check occurs at render time, because the compiled
        view can be cached.

        Do not add the `t-if` when branding is active (edit mode or translation
        mode), because the user must be able to edit or translate the node.

        Note that the `t-if` will be ignored by `check_datetime_visibility` at
        render time if the context contains `rendering_bundle` or
        `rendering_new_page_template`. The check is not made here to avoid
        having to add these two keys to the cache.

        Elements outside their visibility datetime range are always hidden
        outside edit / translation mode, see `hideOutOfDatetimeRangeElements`.

        The `data-visibility` attributes must be static.
        Trying to compile `t-att-...` or `t-attf-...` will produce an error.
        Dictionary forms (`t-att="{...}"`) can't be detected. In this case the
        node will silently leak into the page's HTML independently on branding
        and `hideOutOfDatetimeRangeElements` will hide it. """
        dynamic_atts = {
            f'{directive}-data-visibility{suffix}'
            for directive in ('t-att', 't-attf')
            for suffix in ('-from', '-until')
        }
        if dynamic_atts & set(el.attrib.keys()):
            raise SyntaxError("A node cannot have a dynamic visibility or visibility datetime range")
        is_conditional = el.attrib.get("data-visibility") == "conditional"
        has_datetime_range = "data-visibility-from" in el.attrib or "data-visibility-until" in el.attrib
        if is_conditional and has_datetime_range:
            # Check independently of branding, so the template does not fail only for the visitors.
            if {'t-if', 't-elif', 't-else'} & set(el.attrib.keys()):
                raise SyntaxError("A node with a visibility datetime range cannot have t-if, t-elif or t-else directives")
            skip_datetime_check = (
                compile_context.get("inherit_branding") or
                compile_context.get("edit_translations")
            )
            if not skip_datetime_check:
                visible_from, visible_until = self._get_visibility_datetime_range(el)
                el.set('t-if', f"check_datetime_visibility({visible_from!r}, {visible_until!r})")

        scope_allowed_record_expressions = el.attrib.pop('t-scope-allowed-record-expressions', None)
        if scope_allowed_record_expressions:
            scope_allowed_record_expressions = const_eval(scope_allowed_record_expressions)
            if not isinstance(scope_allowed_record_expressions, dict):
                raise SyntaxError("t-scope-allowed-record-expressions must contain a const dict")
            if any('"' in key for key in scope_allowed_record_expressions):
                # TODO: handle it (instead of using tricks with {{}})
                raise SyntaxError("t-scope-allowed-record-expressions's keys do not support double quotes (\")")
            allowed_record_expressions = {
                **compile_context.get('allowed_record_expressions', {}),
                **scope_allowed_record_expressions,
            }
            compile_context = {**compile_context, 'allowed_record_expressions': allowed_record_expressions}

        if 'allowed_record_expressions' in compile_context and el.get('data-oe-model'):
            el.attrib['t-attf-data-oe-allowed-record-expressions'] = json.dumps({
                record_expr: record_model + ",{{" + record_expr + ".id}}"
                for record_expr, record_model in compile_context['allowed_record_expressions'].items()
            })
        return super()._compile_node(el, compile_context, level)
