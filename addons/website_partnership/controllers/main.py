# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.http import request, route
from odoo.addons.website.controllers.main import QueryURL
from odoo.addons.website_partner.controllers.main import WebsitePartnerPage

from odoo.tools.translate import LazyTranslate

_lt = LazyTranslate(__name__)


class WebsitePartnership(WebsitePartnerPage):
    _references_per_page = 40

    def _get_grades(self, grade, grade_domain):
        partner_obj = request.env['res.partner']

        # Group by grade
        grade_groups = partner_obj.sudo()._read_group(
            grade_domain, ["grade_id"], ["__count"], order="grade_id")
        # Keep the selected grade when none of its partners match the search,
        # otherwise the filters would no longer show any grade as selected.
        grade_sudo = grade and grade.sudo()
        if (
            grade_sudo
            and grade_sudo not in (g_grade for g_grade, __ in grade_groups)
            and grade_sudo.active
            and (
                grade_sudo.website_published
                or request.env.user.has_group('website.group_website_restricted_editor')
            )
        ):
            grade_groups = sorted(
                [*grade_groups, (grade_sudo, 0)], key=lambda group: group[0].sequence,
            )

        grades = [{
            'grade_id_count': sum(count for __, count in grade_groups),
            'grade_id': (0, ""),
            'active': grade is None,
        }]
        for g_grade, count in grade_groups:
            grades.append({
                'grade_id_count': count,
                'grade_id': (g_grade.id, g_grade.display_name),
                'active': grade and grade.id == g_grade.id,
            })
        return grades

    def _get_partner_search_term(self, post):
        if not self.env.website.is_view_active("website_partnership.search_setting"):
            return ''
        return post.get('search', '')

    def _get_partner_search_options(self, grade=None, **post):
        """ Return the options of the `partners` search type for the current filters. """
        return {
            'searchType': 'partners',
            'allowFuzzy': not post.get('noFuzzy'),
            'grade': str(grade.id) if grade else None,
        }

    def _search_partners(self, search, options, limit=None):
        """ Search the partners the way the search bar suggests them.

        :param limit: maximum number of partners to fetch, the count stays the
            total number of matching partners
        :return: tuple of the matching partners, their count and the term they
            were found with instead of `search` if `search` matched nothing
        """
        # No offset: with one, the count would only cover the fetched partners.
        count, details, fuzzy_term = self.env.website._search_with_fuzzy(
            'partners', search, offset=0, limit=limit, order=None, options=options)
        return details[0].get('results', request.env['res.partner']), count, fuzzy_term

    def _get_partners_domain(self, search, options):
        """ Return the domain of the partners matching `search` for the given options. """
        detail = self.env.website._search_get_details('partners', order=None, options=options)[0]
        return request.env['res.partner']._search_build_domain(
            detail['base_domain'], search, detail['search_fields'], detail.get('search_extra'))

    def _get_partners_detail_values(self, partner_id, **post):
        values = super()._get_partners_detail_values(partner_id, **post)
        if grade_id := post.get('grade_id'):
            values.update({'current_grade': request.env['res.partner.grade'].browse(int(grade_id)).exists()})
        return values

    def _get_partners_values(self, grade=None, page=0, references_per_page=20, **post):
        search = self._get_partner_search_term(post)
        options = self._get_partner_search_options(grade=grade, **post)

        partners, partner_count, fuzzy_search = self._search_partners(
            search, options, limit=max(page, 1) * references_per_page)
        grades = self._get_grades(grade, self._get_partners_domain(
            fuzzy_search or search, dict(options, grade=None)))

        # format pager
        slug = request.env['ir.http']._slug
        url = f"/partners/grade/{slug(grade)}" if grade else "/partners"
        url_args = {}
        if search:
            url_args['search'] = search
        pager = self.env.website.pager(
            url=url, total=partner_count, page=page, step=references_per_page, scope=7,
            url_args=url_args)
        partners = partners[pager['offset']:pager['offset'] + references_per_page]

        keep = QueryURL('/partners', ['grade'],
            grade=grade,
            **{key: value for key, value in post.items() if (key == 'search')}
        )

        values = {
            'grades': grades,
            'current_grade': grade,
            'partners': partners,
            'pager': pager,
            'searches': post,
            'search': search,
            'search_count': partner_count,
            'fuzzy_search': fuzzy_search,
            'keep_partners_url': keep,
            # Like the request URL, without the page.
            'partners_url': keep(search=0),
        }
        return values

    @route([
        '/partners',
        '/partners/page/<int:page>',

        '/partners/grade/<model("res.partner.grade"):grade>',
        '/partners/grade/<model("res.partner.grade"):grade>/page/<int:page>',
    ], type='http', auth="public", website=True, replica=True, list_as_website_content=_lt("Partners"))
    def partners(self, grade=None, page=0, **post):
        values = self._get_partners_values(
            grade=grade,
            page=page,
            references_per_page=self._references_per_page,
            **post
        )
        return request.render("website_partnership.index_layout", values)
