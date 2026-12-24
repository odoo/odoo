# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from datetime import UTC
from zoneinfo import ZoneInfo

from odoo import _, api, fields, models
from odoo.fields import Domain
from odoo.tools import html_escape
from odoo.tools.json import scriptsafe as json_scriptsafe
from odoo.tools.translate import html_translate

from odoo.addons.portal.controllers.thread import PortalWebClientController
from odoo.addons.website.tools import images_from_html, text_from_html


class BlogBlog(models.Model):
    _name = 'blog.blog'
    _description = 'Blog'
    _inherit = [
        'mail.thread',
        'website.seo.metadata',
        'website.multi.mixin',
        'website.located.mixin',
        'website.cover_properties.mixin',
        'website.searchable.mixin',
        'website.structured_data.mixin',
    ]
    _order = 'name'

    _CUSTOMER_HEADERS_LIMIT_COUNT = 0  # never use X-Msg-To headers

    def _default_sequence(self):
        return (self.search([], order="sequence desc", limit=1).sequence or 0) + 1

    sequence = fields.Integer("Sequence", default=_default_sequence)
    name = fields.Char('Blog Name', required=True, translate=True)
    subtitle = fields.Char('Blog Subtitle', translate=True)
    active = fields.Boolean('Active', default=True)
    content = fields.Html(
        'Content', translate=html_translate,
        sanitize_overridable=True,
        sanitize_attributes=False, sanitize_form=False)
    blog_post_ids = fields.One2many('blog.post', 'blog_id', 'Blog Posts')
    blog_post_count = fields.Integer("Posts", compute='_compute_blog_post_count')

    def _compute_website_url(self):
        super()._compute_website_url()
        for record in self:
            if record.id:
                record.website_url = '/blog/%s' % self.env['ir.http']._slug(record)

    @api.depends('blog_post_ids')
    def _compute_blog_post_count(self):
        for record in self:
            record.blog_post_count = len(record.blog_post_ids)

    def write(self, vals):
        res = super().write(vals)
        if 'active' in vals:
            # archiving/unarchiving a blog does it on its posts, too
            post_ids = self.env['blog.post'].with_context(active_test=False).search([
                ('blog_id', 'in', self.ids)
            ])
            for blog_post in post_ids:
                blog_post.active = vals['active']
        return res

    def message_post(self, *, parent_id=False, subtype_id=False, **kwargs):
        """ Temporary workaround to avoid spam. If someone replies on a channel
        through the 'Presentation Published' email, it should be considered as a
        note as we don't want all channel followers to be notified of this answer. """
        self.ensure_one()
        if parent_id:
            parent_message = self.env['mail.message'].sudo().browse(parent_id)
            if parent_message.subtype_id and parent_message.subtype_id == self.env.ref('website_blog.mt_blog_blog_published'):
                subtype_id = self.env.ref('mail.mt_note').id
        return super().message_post(parent_id=parent_id, subtype_id=subtype_id, **kwargs)

    def all_tags(self, join=False, min_limit=1):
        BlogTag = self.env['blog.tag']
        req = """
            SELECT
                p.blog_id, count(*), r.blog_tag_id
            FROM
                blog_post_blog_tag_rel r
                    join blog_post p on r.blog_post_id=p.id
            WHERE
                p.blog_id in %s
            GROUP BY
                p.blog_id,
                r.blog_tag_id
            ORDER BY
                count(*) DESC
        """
        self.env.cr.execute(req, [tuple(self.ids)])
        tag_by_blog = {i.id: [] for i in self}
        all_tags = set()
        for blog_id, freq, tag_id in self.env.cr.fetchall():
            if freq >= min_limit:
                if join:
                    all_tags.add(tag_id)
                else:
                    tag_by_blog[blog_id].append(tag_id)

        if join:
            return BlogTag.browse(all_tags)

        for blog_id in tag_by_blog:
            tag_by_blog[blog_id] = BlogTag.browse(tag_by_blog[blog_id])

        return tag_by_blog

    def _prepare_jsonld_vals(self):
        self.ensure_one()
        base_url = self.get_base_url()
        blog_url = self._get_localized_absolute_url()
        vals = {
            '@type': 'Blog',
            '@id': f'{blog_url}/#blog',
            'name': self.name,
            'url': blog_url,
            'publisher': {'@id': f'{base_url}/#organization'},
        }
        if self.subtitle:
            vals['description'] = self.subtitle
        return vals

    def _get_breadcrumb_items(self, is_detail_page=False):
        items = super()._get_breadcrumb_items(is_detail_page)
        items.append((self.env._("Blog Posts"), '/blog'))
        if is_detail_page:
            items.append((self.name, self.website_url))
        return items


class BlogTagCategory(models.Model):
    _name = 'blog.tag.category'
    _description = 'Blog Tag Category'
    _order = 'name'

    name = fields.Char('Name', required=True, translate=True)
    tag_ids = fields.One2many('blog.tag', 'category_id', string='Tags')

    _name_uniq = models.Constraint(
        'unique (name)',
        'Tag category already exists!',
    )


class BlogTag(models.Model):
    _name = 'blog.tag'
    _description = 'Blog Tag'
    _inherit = ['website.seo.metadata']
    _order = 'name'

    name = fields.Char('Name', required=True, translate=True)
    category_id = fields.Many2one('blog.tag.category', 'Category', index=True)
    color = fields.Integer('Color')
    post_ids = fields.Many2many('blog.post', string='Posts')

    _name_uniq = models.Constraint(
        'unique (name)',
        'Tag name already exists!',
    )


class BlogPost(models.Model):
    _name = 'blog.post'
    _description = "Blog Post"
    _inherit = ['mail.thread', 'website.seo.metadata', 'website.published.multi.mixin',
        'website.page_visibility_options.mixin',
        'website.cover_properties.mixin',
        'website.searchable.mixin',
        'website.structured_data.mixin',
        'website.trackable.mixin',
    ]
    _website_track_field = 'blog_post_id'
    _order = 'id DESC'
    _mail_post_access = 'read'
    _add_seo_rels = True

    def _compute_website_url(self):
        super(BlogPost, self)._compute_website_url()
        for blog_post in self:
            if blog_post.id:
                blog_post.website_url = "/blog/%s/%s" % (self.env['ir.http']._slug(blog_post.blog_id), self.env['ir.http']._slug(blog_post))

    def _default_content(self):
        text = html_escape(_("Start writing here..."))
        return """
        <section class="s_text_block" data-snippet="s_text_block">
            <div class="container s_allow_columns">
                <p>%(text)s</p>
            </div>
        </section>
        """ % {"text": text}
    name = fields.Char('Title', required=True, translate=True, default='')
    subtitle = fields.Char('Sub Title', translate=True)
    author_id = fields.Many2one('res.partner', 'Author', default=lambda self: self.env.user.partner_id, index='btree_not_null')
    author_avatar = fields.Binary(related='author_id.image_128', string="Avatar", readonly=False)
    author_name = fields.Char(related='author_id.display_name', string="Author Name", readonly=False, store=True, depends=('author_id.name',))
    active = fields.Boolean('Active', default=True)
    blog_id = fields.Many2one('blog.blog', 'Blog', required=True, index=True, ondelete='cascade', default=lambda self: self.env['blog.blog'].search([], limit=1))
    recommended_next_post_id = fields.Many2one('blog.post', string="Recommended Next Post",
        help="Next blog post that will be shown as the next article to users at the bottom of the blog post.")
    tag_ids = fields.Many2many('blog.tag', string='Tags')
    content = fields.Html(
        'Content', default=_default_content, translate=html_translate,
        sanitize_overridable=True,
        sanitize_attributes=False, sanitize_form=False)
    teaser = fields.Text('Teaser', compute='_compute_teaser', inverse='_set_teaser', translate=True)
    teaser_manual = fields.Text(string='Teaser Content', translate=True)

    # creation / update stuff
    create_date = fields.Datetime('Created on', readonly=True)
    create_uid = fields.Many2one('res.users', 'Created by', readonly=True)
    write_date = fields.Datetime('Last Updated on', readonly=True)
    write_uid = fields.Many2one('res.users', 'Last Contributor', readonly=True)
    visits = fields.Integer('No of Views', copy=False, default=0, readonly=True)
    website_id = fields.Many2one(related='blog_id.website_id', readonly=True, store=True)
    comment_count = fields.Integer("Comment count", compute='_compute_comment_count')

    def _compute_comment_count(self):
        # sudo: mail.message - published comments, domain restricted to shared messages
        count_by_post = dict(self.env['mail.message'].sudo()._read_group(
            domain=PortalWebClientController._get_portal_message_fetch_domain(self),
            groupby=["res_id"],
            aggregates=['__count'],
        ))
        for post in self:
            post.comment_count = count_by_post.get(post.id, 0)

    @api.depends('content', 'teaser_manual')
    def _compute_teaser(self):
        for blog_post in self:
            if blog_post.teaser_manual:
                blog_post.teaser = blog_post.teaser_manual
            else:
                content = text_from_html(blog_post.content, True)
                blog_post.teaser = content[:200] + '...'

    def _set_teaser(self):
        for blog_post in self:
            if not blog_post.with_context(lang='en_US').teaser_manual:
                # By default, if no teaser is set in english, it will use the
                # first 200 characters of the content. We don't want to break
                # that when adding a manual teaser in a translation.
                # That's how the ORM work: when setting a translation value, if
                # there is no source value, the source will also receive the
                # translation value
                blog_post.update_field_translations('teaser_manual', {'en_US': ''})
            blog_post.teaser_manual = blog_post.teaser

    def _check_for_action_post_publish(self):
        """Send notification when a post goes live for the first time."""
        self.ensure_one()
        force_publish = self.env.context.get('force_website_published')
        if (force_publish or self.website_published) and self.active and not self.published_date:
            return self.blog_id.message_post_with_source(
                'website_blog.blog_post_template_new_post',
                subject=self.name,
                render_values={'post': self},
                subtype_xmlid='website_blog.mt_blog_blog_published',
            )
        return self.env['mail.message']

    @api.model_create_multi
    def create(self, vals_list):
        return super(BlogPost, self.with_context(mail_create_nolog=True)).create(vals_list)

    def write(self, vals):
        new_vals = dict(vals)
        if new_vals.get('active') is False:
            new_vals['is_published'] = False
        return super().write(new_vals)

    def _get_access_action(self, access_uid=None, force_website=False):
        """ Instead of the classic form view, redirect to the post on website
        directly if user is an employee or if the post is published. """
        self.ensure_one()
        user = self.env['res.users'].sudo().browse(access_uid) if access_uid else self.env.user
        if not force_website and user.share and not self.sudo().website_published:
            return super(BlogPost, self)._get_access_action(access_uid=access_uid, force_website=force_website)
        return {
            'type': 'ir.actions.act_url',
            'url': self.website_url,
            'target': 'self',
            'target_type': 'public',
            'res_id': self.id,
        }

    def _notify_get_recipients_groups(self, message, model_description):
        groups = super()._notify_get_recipients_groups(message, model_description)
        if not self:
            return groups

        self.ensure_one()
        if self.website_published:
            for _group_name, _group_method, group_data in groups:
                group_data['has_button_access'] = True

        return groups

    def _notify_thread_by_inbox(self, message, recipients_data, **kwargs):
        # Override to avoid keeping all notified recipients of a comment.
        # We avoid tracking needaction on post comments. Only emails should be
        # sufficient.
        if message.message_type == 'comment':
            return
        return super()._notify_thread_by_inbox(message, recipients_data, **kwargs)

    def _default_website_meta(self):
        res = super(BlogPost, self)._default_website_meta()
        res['default_opengraph']['og:description'] = self.subtitle
        res['default_opengraph']['og:type'] = 'article'
        res['default_opengraph']['article:published_time'] = self.published_date
        res['default_opengraph']['article:modified_time'] = self.write_date
        res['default_opengraph']['article:tag'] = self.tag_ids.mapped('name')
        # background-image might contain single quotes eg `url('/my/url')`
        res['default_opengraph']['og:image'] = json_scriptsafe.loads(self.cover_properties).get('background-image', 'none')[4:-1].strip("\"'")
        res['default_opengraph']['og:title'] = self.name
        res['default_meta_description'] = self.subtitle
        return res

    def _mail_get_operation_for_mail_message_operation(self, message_operation):
        if (
            message_operation == 'create'
            and not self.env.user._is_internal()
            and not self.env['website'].is_view_active('website_blog.opt_blog_post_comment')
        ):
            return [(Domain.TRUE, 'write')]
        return super()._mail_get_operation_for_mail_message_operation(message_operation)

    @api.model
    def _get_date_domain(self, website, date_begin, date_end):
        """Return the domain of the posts between two dates.

        :param website: website whose timezone the dates are in
        :param str date_begin: start of the period, included
        :param str date_end: end of the period, excluded
        """
        website_tz = ZoneInfo(website._get_tz())

        def to_utc(date):
            local_date = fields.Datetime.to_datetime(date).replace(tzinfo=website_tz)
            return local_date.astimezone(UTC).replace(tzinfo=None)

        return Domain('published_date', '>=', to_utc(date_begin)) & Domain('published_date', '<', to_utc(date_end))

    @api.model
    def _search_get_detail(self, website, order, options):
        blog = options.get('blog')
        tags = options.get('tag')
        date_begin = options.get('date_begin')
        date_end = options.get('date_end')
        state = options.get('state')
        domain = [website.website_domain()]
        if blog:
            domain.append([('blog_id', '=', self.env['ir.http']._unslug(blog)[1])])
        if tags:
            active_tag_ids = [self.env['ir.http']._unslug(tag)[1] for tag in tags.split(',')] or []
            if active_tag_ids:
                tags = self.env['blog.tag'].browse(active_tag_ids)
                tags_by_category = defaultdict(list)
                for tag in tags:
                    tags_by_category[tag.category_id.id].append(tag.id)
                domain.extend([
                    [('tag_ids', 'in', ids)]
                    for ids in tags_by_category.values()
                ])
        if date_begin and date_end:
            domain.append(self._get_date_domain(website, date_begin, date_end))
        if self.env.user.has_group('website.group_website_designer'):
            if state == "published":
                domain.append([("website_published", "=", True)])
            elif state == "unpublished":
                domain.append([("website_published", "=", False), ("publish_on", "=", False)])
            elif state == "scheduled":
                domain.append([("publish_on", "!=", False)])
        else:
            domain.append([("website_published", "=", True)])
        search_fields = ['name', 'author_name', 'tag_ids.name', 'content']
        fetch_fields = ['name', 'website_url', 'author_name', 'content']
        mapping = {
            'name': {'name': 'name', 'type': 'text', 'match': True},
            'website_url': {'name': 'website_url', 'type': 'text', 'truncate': False},
            'search_item_metadata': {'name': 'author_name', 'type': 'text', 'match': True},
            'image_url': {'name': 'image_url', 'type': 'html'},
            'tags': {'name': 'tag_ids', 'type': 'tags', 'match': True},
            'description': {'name': 'content', 'type': 'text', 'html': True, 'match': True},
        }
        return {
            'model': 'blog.post',
            'base_domain': domain,
            'search_fields': search_fields,
            'fetch_fields': fetch_fields,
            'mapping': mapping,
            'icon': 'rss_feed',
            'group_name': self.env._("Blog Articles"),
            'sequence': 60,
        }

    def _search_render_results(self, fetch_fields, mapping, icon, limit):
        results_data = super()._search_render_results(fetch_fields, mapping, icon, limit)
        for post, data in zip(self, results_data):
            data['tag_ids'] = post.tag_ids.read(['name'])
            data['image_url'] = post._get_image_url()
        return results_data

    def _get_customer_portal_message_types(self):
        return ["comment", "email"]

    def _prepare_jsonld_vals(self):
        self.ensure_one()
        base_url = self.get_base_url()
        post_url = self._get_localized_absolute_url()
        blog_url = self.blog_id._get_localized_absolute_url()
        vals = {
            '@type': 'BlogPosting',
            '@id': f'{post_url}/#blogpost',
            'headline': self.name,
            'url': post_url,
            'dateModified': self._to_iso_datetime(self.write_date),
            'publisher': {'@id': f'{base_url}/#organization'},
            'isPartOf': {'@id': f'{blog_url}/#blog'},
        }
        if self.published_date:
            vals['datePublished'] = self._to_iso_datetime(self.published_date)
        if tags := self.tag_ids.mapped('name'):
            vals['keywords'] = ', '.join(tags)
        if self.teaser:
            vals['description'] = self.teaser
        if image_url := self._get_image_url():
            image_url = f'{base_url}{image_url}'
        elif html_images := images_from_html(self.content, base_url):
            image_url = html_images[0]
        if image_url:
            vals['image'] = image_url
        if self.env.lang:
            vals['inLanguage'] = self.env.lang.replace('_', '-')
        if self.content and (content_text := text_from_html(self.content, True)):
            vals['wordCount'] = len(content_text.split())
        if author_sudo := self.author_id.sudo():
            is_company = author_sudo.is_company
            if is_company and author_sudo == self.website_id.company_id.partner_id:
                vals['author'] = {'@id': f'{base_url}/#organization'}
            else:
                author_vals = {
                    '@type': 'Organization' if is_company else 'Person',
                    '@id': f'{base_url}/#{"company" if is_company else "author"}-{author_sudo.id}',
                    'name': author_sudo.display_name,
                }
                if author_sudo.website:
                    author_vals['url'] = author_sudo.website
                if is_company and author_sudo.image_128:
                    author_vals['logo'] = f'{base_url}{self.website_id.image_url(author_sudo, "image_128")}'
                vals['author'] = author_vals
        return vals

    def _get_breadcrumb_items(self, is_detail_page=False):
        if is_detail_page:
            blog = self.blog_id
        else:
            blog = self.env['blog.blog'].browse(self.env.context.get('blog_id'))
        items = blog._get_breadcrumb_items(bool(blog))
        if is_detail_page:
            items.append((self.name, self.website_url))
        return items

    def _get_jsonld_dict(self, is_detail_page=False):
        schemas = super()._get_jsonld_dict(is_detail_page)
        if is_detail_page:
            schemas.append(self._prepare_jsonld_vals())
            return schemas
        current_blog = self.env['blog.blog'].browse(self.env.context.get('blog_id')).exists()
        if current_blog:
            schemas.append(current_blog._prepare_jsonld_vals())
        if self:
            name = current_blog.name if current_blog else self.env._("Blog Posts")
            path = current_blog.website_url if current_blog else '/blog'
            schemas.append(self._build_collectionpage_jsonld_vals(name, path, self))
        return schemas
