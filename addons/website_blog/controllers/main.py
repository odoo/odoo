# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from datetime import timedelta

import babel.dates
import werkzeug

from odoo import fields, http, tools, models
from odoo.addons.base.models.ir_qweb import keep_query
from odoo.addons.website.controllers.main import QueryURL
from odoo.fields import Domain
from odoo.http import request
from odoo.http.session import touch
from odoo.tools import date_utils, html2plaintext
from odoo.tools.misc import get_lang
from odoo.tools import sql
from odoo.tools.translate import LazyTranslate

_lt = LazyTranslate(__name__)


class WebsiteBlog(http.Controller):
    _blog_post_per_page = 12  # multiple of 2,3,4
    _post_comment_per_page = 10

    def tags_list(self, tag_ids, current_tag):
        tag_ids = list(tag_ids)  # required to avoid using the same list
        if current_tag in tag_ids:
            tag_ids.remove(current_tag)
        else:
            tag_ids.append(current_tag)
        tag_ids = request.env['blog.tag'].browse(tag_ids)
        return ','.join(request.env['ir.http']._slug(tag) for tag in tag_ids)

    def nav_list(self, blog=None):
        dom = blog and [('blog_id', '=', blog.id)] or []
        dom += [('website_published', '=', True)]
        # Group the posts in the same timezone as `_get_date_domain`.
        BlogPost = request.env['blog.post'].with_context(tz=self.env.website._get_tz())
        groups = BlogPost._read_group(dom, groupby=['published_date:month'])

        locale = get_lang(request.env).code
        fmt = tools.DEFAULT_SERVER_DATETIME_FORMAT

        res = defaultdict(list)
        for [start] in groups:
            year = babel.dates.format_datetime(start, format='yyyy', locale=locale)
            res[year].append({
                'date_begin': start.strftime(fmt),
                'date_end': (start + models.READ_GROUP_TIME_GRANULARITY['month']).strftime(fmt),
                'month': babel.dates.format_datetime(start, format='MMMM', locale=locale),
                'year': year,
            })
        return res

    def _get_month_start(self, date):
        """Return the start of the month of a date found in an old link."""
        # Old links have the month start of a visitor, converted to UTC. This is
        # up to 14 hours before the month, for a visitor in UTC+14.
        local_date = fields.Datetime.to_datetime(date) + timedelta(hours=14)
        return date_utils.start_of(local_date, 'month')

    def _get_blog_post_search_options(self, blog=None, active_tags=None, date_begin=None, date_end=None, state=None, **post):
        return {
            'allowFuzzy': not post.get('noFuzzy'),
            'blog': str(blog.id) if blog else None,
            'tag': ','.join([str(id) for id in active_tags.ids]),
            'date_begin': date_begin,
            'date_end': date_end,
            'state': state,
        }

    def _prepare_blog_values(self, blogs, blog=False, date_begin=False, date_end=False, tags=False, state=False, page=False, search=None, **post):
        """ Prepare all values to display the blogs index page or one specific blog"""
        BlogPost = request.env['blog.post']
        BlogTag = request.env['blog.tag']

        # prepare domain
        domain = self.env.website.website_domain()

        if blog:
            domain &= Domain('blog_id', '=', blog.id)

        if date_begin and date_end:
            domain &= BlogPost._get_date_domain(self.env.website, date_begin, date_end)
        active_tag_ids = tags and [tag_id for tag_id in [request.env['ir.http']._unslug(tag)[1] for tag in tags.split(',')] if tag_id] or []
        active_tags = BlogTag
        if active_tag_ids:
            active_tags = BlogTag.browse(active_tag_ids).exists()
            fixed_tag_slug = ",".join(request.env['ir.http']._slug(t) for t in active_tags)
            if fixed_tag_slug != tags:
                path = request.httprequest.full_path
                new_url = path.replace("/tag/%s" % tags, fixed_tag_slug and "/tag/%s" % fixed_tag_slug or "", 1)
                if new_url != path:  # check that really replaced and avoid loop
                    return request.redirect(request.env['ir.http']._url_for(new_url), 301)
            domain &= Domain('tag_ids', 'in', active_tags.ids)

        published_count = 0
        unpublished_count = 0
        scheduled_count = 0
        if request.env.user.has_group('website.group_website_designer'):
            count_domain = domain & Domain("website_published", "=", True)
            scheduled_domain = domain & Domain("publish_on", "!=", False)
            published_count = BlogPost.search_count(count_domain)
            scheduled_count = BlogPost.search_count(scheduled_domain)
            unpublished_count = BlogPost.search_count(domain) - published_count - scheduled_count

            if state == "published":
                domain &= Domain("website_published", "=", True)
            elif state == "unpublished":
                domain &= Domain("website_published", "=", False) & Domain("publish_on", "=", False)
            elif state == "scheduled":
                domain &= Domain("publish_on", "!=", False)
        else:
            domain &= Domain("website_published", "=", True)

        offset = (page - 1) * self._blog_post_per_page

        options = self._get_blog_post_search_options(
            blog=blog,
            active_tags=active_tags,
            date_begin=date_begin,
            date_end=date_end,
            state=state,
            **post
        )
        total, details, fuzzy_search_term = self.env.website._search_with_fuzzy('blog_post', search,
            offset=0, limit=page * self._blog_post_per_page, order="is_published desc, published_date desc, id asc", options=options)
        posts = details[0].get('results', BlogPost)
        posts = posts[offset:offset + self._blog_post_per_page]

        url_args = dict()
        if search:
            url_args["search"] = search

        if date_begin and date_end:
            url_args["date_begin"] = date_begin
            url_args["date_end"] = date_end

        pager = tools.lazy(lambda: self.env.website.pager(
            url=request.httprequest.path.partition('/page/')[0],
            total=total,
            page=page,
            step=self._blog_post_per_page,
            url_args=url_args,
        ))

        if not blogs:
            all_tags = request.env['blog.tag']
        else:
            all_tags = tools.lazy(lambda: blogs.all_tags(join=True) if not blog else blogs.all_tags().get(blog.id, request.env['blog.tag']))

        tags_by_category = tools.lazy(lambda: {
            category.id: tags.sorted(lambda tag: tag.name.upper())
            for category, tags in all_tags.grouped('category_id').items()
            if category
        })
        tag_category = tools.lazy(lambda: sorted(all_tags.mapped('category_id'), key=lambda category: category.name.upper()))
        other_tags = tools.lazy(lambda: sorted(all_tags.filtered(lambda x: not x.category_id), key=lambda tag: tag.name.upper()))
        nav_list = tools.lazy(lambda: self.nav_list(blog))
        # and avoid accessing related blogs one by one
        posts.blog_id

        return {
            'date_begin': date_begin,
            'date_end': date_end,
            'other_tags': other_tags,
            'tag_category': tag_category,
            'tags_by_category': tags_by_category,
            'nav_list': nav_list,
            'tags_list': self.tags_list,
            'pager': pager,
            'posts': posts.with_prefetch(),
            'tag': tags,
            'active_tag_ids': active_tags.ids,
            'domain': domain,
            'state_info': state and {"state": state, "published": published_count, "unpublished": unpublished_count, "scheduled": scheduled_count},
            'blogs': blogs,
            'blog': blog,
            'search': fuzzy_search_term or search,
            'search_count': total,
            'original_search': fuzzy_search_term and search,
        }

    def sitemap_blog(env, rule, qs):
        Blog = env['blog.blog']
        domain = env.website.website_domain()
        blogs = tools.lazy(lambda: Blog.search(domain, order="sequence"))
        slug = env['ir.http']._slug

        def match(loc):
            return not qs or qs.lower() in loc.lower()

        if len(blogs) > 1:
            if match('/blog'):
                yield {'loc': '/blog'}

        for blog in blogs:
            loc = f'/blog/{slug(blog)}'
            if match(loc):
                yield {'loc': loc}

    @http.route([
        '/blog',
        '/blog/page/<int:page>',
        '/blog/tag/<string:tag>',
        '/blog/tag/<string:tag>/page/<int:page>',
        '''/blog/<model("blog.blog"):blog>''',
        '''/blog/<model("blog.blog"):blog>/page/<int:page>''',
        '''/blog/<model("blog.blog"):blog>/tag/<string:tag>''',
        '''/blog/<model("blog.blog"):blog>/tag/<string:tag>/page/<int:page>''',
    ], type='http', auth="public", website=True, sitemap=sitemap_blog, list_as_website_content=_lt("Blogs"))
    def blog(self, blog=None, tag=None, page=1, search=None, **opt):
        Blog = request.env['blog.blog']
        blogs = tools.lazy(lambda: Blog.search(self.env.website.website_domain(), order="sequence"))

        if not blog and len(blogs) == 1:
            url = QueryURL('/blog/%s' % request.env['ir.http']._slug(blogs[0]), search=search, **opt)()
            return request.redirect(url, code=302)

        date_begin, date_end = opt.get('date_begin'), opt.get('date_end')

        # Crawlers and old links use GET: redirect them to the first tag.
        # Filter links use POST (see post_link): no redirect.
        # The search form and the "Translate" button use GET too, but a redirect
        # would break them.
        if tag and request.httprequest.method == 'GET' and search is None and not opt.get('edit_translations'):
            first_tag = tag.split(',')[0]
            if first_tag != tag or date_begin or date_end:
                url = QueryURL('' if blog else '/blog', ['blog', 'tag'], blog=blog, tag=first_tag)()
                return request.redirect(request.env['ir.http']._url_for(url), code=301)

        if date_begin and date_end and request.httprequest.method == 'GET':
            month_begin = self._get_month_start(date_begin)
            next_month = month_begin + models.READ_GROUP_TIME_GRANULARITY['month']
            month_end = max(self._get_month_start(date_end), next_month)
            dates = {
                'date_begin': fields.Datetime.to_string(month_begin),
                'date_end': fields.Datetime.to_string(month_end),
            }
            if dates != {'date_begin': date_begin, 'date_end': date_end}:
                url = f"{request.httprequest.path}?{keep_query('*', **dates)}"
                return request.redirect(request.env['ir.http']._url_for(url), code=301)

        values = self._prepare_blog_values(blogs=blogs, blog=blog, tags=tag, page=page, search=search, **opt)

        # in case of a redirection need by `_prepare_blog_values` we follow it
        if isinstance(values, werkzeug.wrappers.Response):
            return values

        if blog:
            values['main_object'] = blog
        values['blog_url'] = QueryURL('/blog', ['blog', 'tag'], blog=blog, tag=tag, date_begin=date_begin, date_end=date_end, search=search)

        posts = values['posts']
        if blog:
            # Scope the listing to this blog for the breadcrumb + CollectionPage;
            # the posts recordset alone can't tell which /blog/<blog> page it's for.
            posts = posts.with_context(blog_id=blog.id)
        values['structured_data'] = posts._render_jsonld()

        return request.render("website_blog.blog_post_short", values)

    @http.route(['''/blog/<model("blog.blog"):blog>/feed'''], type='http', auth="public", website=True, sitemap=False)
    def blog_feed(self, blog, limit='15', **kwargs):
        v = {}
        v['blog'] = blog
        v['base_url'] = blog.get_base_url()
        v['posts'] = request.env['blog.post'].search([
            ('blog_id', '=', blog.id),
            ('website_published', '=', True),
        ], limit=min(int(limit), 50), order="published_date DESC")
        v['html2plaintext'] = html2plaintext
        r = request.render("website_blog.blog_feed", v, headers=[('Content-Type', 'application/atom+xml'), ('X-Robots-Tag', 'noindex')])
        return r

    @http.route([
        '''/blog/<model("blog.blog"):blog>/post/<model("blog.post"):blog_post>''',
    ], type='http', auth="public", website=True, sitemap=False)
    def old_blog_post(self, blog, blog_post, **post):
        # Compatibility pre-v14
        return request.redirect("/blog/%s/%s" % (request.env['ir.http']._slug(blog), request.env['ir.http']._slug(blog_post)), code=301)

    def sitemap_blog_post(env, rule, qs):
        BlogPost = env['blog.post']
        IrHttp = env['ir.http']
        posts = BlogPost.search([('website_published', '=', True)])

        for post in posts:
            # Canonical path: /blog/<blog>/<post>
            blog = post.blog_id
            canonical_url = f"/blog/{IrHttp._slug(blog)}/{IrHttp._slug(post)}"

            if not qs or qs.lower() in canonical_url.lower():
                # blog posts should also have lastmod for seo purposes.
                yield {
                    "loc": canonical_url,
                    "lastmod": (post.write_date or post.create_date).date(),
                }

    @http.route([
        '''/blog/<model("blog.blog"):blog>/<model("blog.post", "[('blog_id','=',blog.id)]"):blog_post>''',
    ], type='http', auth="public", website=True, sitemap=sitemap_blog_post)
    def blog_post(self, blog, blog_post, tag_id=None, page=1, enable_editor=None, **post):
        """ Prepare all values to display the blog.

        :return dict values: values for the templates, containing

         - 'blog_post': browse of the current post
         - 'blog': browse of the current blog
         - 'blogs': list of browse records of blogs
         - 'tag': current tag, if tag_id in parameters
         - 'tags': all tags, for tag-based navigation
         - 'pager': a pager on the comments
         - 'nav_list': a dict [year][month] for archives navigation
         - 'next_post': next blog post, to direct the user towards the next interesting post
        """
        BlogPost = request.env['blog.post']
        date_begin, date_end = post.get('date_begin'), post.get('date_end')

        domain = self.env.website.website_domain()
        blogs = blog.search(domain, order="sequence")

        tag = None
        if tag_id:
            tag = request.env['blog.tag'].browse(int(tag_id))
        blog_url = QueryURL('', ['blog', 'tag'], blog=blog_post.blog_id, tag=tag, date_begin=date_begin, date_end=date_end)

        if not blog_post.blog_id.id == blog.id:
            return request.redirect("/blog/%s/%s" % (request.env['ir.http']._slug(blog_post.blog_id), request.env['ir.http']._slug(blog_post)), code=301)

        tags = request.env['blog.tag'].search([])

        # Find next Post
        blog_post_domain = [('blog_id', '=', blog.id)]
        if not request.env.user.has_group('website_blog.group_website_blog_manager'):
            blog_post_domain += [('website_published', '=', True)]

        all_post = BlogPost.search(blog_post_domain)

        if blog_post not in all_post:
            return request.redirect("/blog/%s" % (request.env['ir.http']._slug(blog_post.blog_id)))

        next_post = blog_post.recommended_next_post_id
        is_next_post_recommended = True
        if (
            not next_post
            or not next_post.sudo().is_published
            or next_post.website_id.id not in (False, self.env.website.id)
        ):
            # Fallback to the next post in the list.
            all_post_ids = all_post.ids
            current_blog_post_index = all_post_ids.index(blog_post.id)
            nb_posts = len(all_post_ids)
            next_post_id = all_post_ids[(current_blog_post_index + 1) % nb_posts] if nb_posts > 1 else None
            next_post = next_post_id and BlogPost.browse(next_post_id) or False
            is_next_post_recommended = False

        values = {
            'tags': tags,
            'tag': tag,
            'blog': blog,
            'blog_post': blog_post,
            'blogs': blogs,
            'main_object': blog_post,
            'nav_list': self.nav_list(blog),
            'enable_editor': enable_editor,
            'next_post': next_post,
            'is_next_post_recommended': is_next_post_recommended,
            'date': date_begin,
            'blog_url': blog_url,
            'structured_data': blog_post._render_jsonld(is_detail_page=True),
        }
        response = request.render("website_blog.blog_post_complete", values)

        if blog_post.id not in request.session.get('posts_viewed', []):
            if sql.increment_fields_skiplock(blog_post, 'visits'):
                if not request.session.get('posts_viewed'):
                    request.session['posts_viewed'] = []
                request.session['posts_viewed'].append(blog_post.id)
                touch(request.session)
        return response
