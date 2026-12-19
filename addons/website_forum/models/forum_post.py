# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
import math
import re
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime

from odoo import api, fields, models, tools, _
from odoo.exceptions import UserError, ValidationError, AccessError
from odoo.fields import Domain
from odoo.tools import sql, SQL
from odoo.tools.mail import email_normalize, formataddr
from odoo.addons.website.tools import add_seo_rels_to_links

_logger = logging.getLogger(__name__)


class ForumPost(models.Model):
    _name = 'forum.post'
    _description = 'Forum Post'
    _inherit = [
        'website.seo.metadata',
        'website.located.mixin',
        'website.searchable.mixin',
        'website.structured_data.mixin',
    ]
    _order = "is_correct DESC, vote_count DESC, last_activity_date DESC"

    name = fields.Char('Title')
    forum_id = fields.Many2one('forum.forum', string='Forum', required=True, index=True)
    content = fields.Html('Content', strip_style=True)
    plain_content = fields.Text(
        'Plain Content',
        compute='_compute_plain_content', store=True)
    tag_ids = fields.Many2many('forum.tag', 'forum_tag_rel', 'forum_post_id', 'forum_tag_id', string='Tags')
    state = fields.Selection(
        [
            ('active', 'Active'), ('pending', 'Waiting Validation'),
            ('close', 'Closed'), ('offensive', 'Offensive'),
            ('flagged', 'Flagged'),
        ], string='Status', default='active')
    views = fields.Integer('Views', default=0, readonly=True, copy=False)
    active = fields.Boolean('Active', default=True)

    comment_ids = fields.One2many('forum.post.comment', 'post_id', string='Comments')

    website_id = fields.Many2one(related='forum_id.website_id', readonly=True)

    # history
    create_date = fields.Datetime('Asked on', index=True, readonly=True)
    create_uid = fields.Many2one('res.users', string='Created by', index=True, readonly=True)
    write_date = fields.Datetime('Updated on', index=True, readonly=True)
    write_date_content = fields.Datetime('Content Updated on')
    last_activity_date = fields.Datetime(
        'Last activity on', readonly=True, required=True, default=fields.Datetime.now,
        help="Field to keep track of a post's last activity. Updated whenever it is replied to, "
             "or when a comment is added on the post or one of its replies."
    )
    write_uid = fields.Many2one('res.users', string='Updated by', index=True, readonly=True)
    relevancy = fields.Float('Relevance', compute="_compute_relevancy", store=True)

    # vote
    vote_ids = fields.One2many('forum.post.vote', 'post_id', string='Votes')
    user_vote = fields.Integer('My Vote', compute='_compute_user_vote')
    vote_count = fields.Integer('Total Votes', compute='_compute_vote_count', store=True)

    # favorite
    favourite_ids = fields.Many2many('res.users', string='Favourite', groups='base.group_erp_manager')
    user_favourite = fields.Boolean(
        'Is Favourite',
        compute='_compute_user_favourite',
        inverse='_inverse_user_favourite',
        search='_search_user_favourite',
        compute_sudo=True,
    )
    favourite_count = fields.Integer('Favorite', compute='_compute_favorite_count', store=True)

    # hierarchy
    is_correct = fields.Boolean('Correct', help='Correct answer or answer accepted')
    parent_id = fields.Many2one(
        'forum.post', string='Question',
        ondelete='cascade', readonly=True, index=True)
    self_reply = fields.Boolean('Reply to own question', compute='_compute_self_reply', store=True)
    child_ids = fields.One2many(
        'forum.post', 'parent_id', string='Post Answers',
        ui_domain="[('forum_id', '=', forum_id)]")
    child_count = fields.Integer('Answers', compute='_compute_child_count', store=True)
    list_answer_ids = fields.Many2many(
        'forum.post', string='Answers Shown in Lists', compute='_compute_list_answer_ids',
        help="The last 4 answers in the default order, not written by the author of the question.")
    uid_has_answered = fields.Boolean('Has Answered', compute='_compute_uid_has_answered')
    has_validated_answer = fields.Boolean(
        'Is answered',
        compute='_compute_has_validated_answer', store=True)

    # offensive moderation tools
    flag_user_id = fields.Many2one('res.users', string='Flagged by')
    moderator_id = fields.Many2one('res.users', string='Reviewed by', readonly=True)

    # closing
    closed_reason_id = fields.Many2one('forum.post.reason', string='Reason', copy=False)
    closed_uid = fields.Many2one('res.users', string='Closed by', readonly=True, copy=False)
    closed_date = fields.Datetime('Closed on', readonly=True, copy=False)

    # karma calculation and access
    karma_accept = fields.Integer(
        'Convert comment to answer',
        compute='_compute_post_karma_rights', compute_sudo=False)
    karma_edit = fields.Integer(
        'Karma to edit',
        compute='_compute_post_karma_rights', compute_sudo=False)
    karma_close = fields.Integer(
        'Karma to close',
        compute='_compute_post_karma_rights', compute_sudo=False)
    karma_unlink = fields.Integer(
        'Karma to unlink',
        compute='_compute_post_karma_rights', compute_sudo=False)
    karma_comment = fields.Integer(
        'Karma to comment',
        compute='_compute_post_karma_rights', compute_sudo=False)
    karma_comment_convert = fields.Integer(
        'Karma to convert comment to answer',
        compute='_compute_post_karma_rights', compute_sudo=False)
    karma_flag = fields.Integer(
        'Flag a post as offensive',
        compute='_compute_post_karma_rights', compute_sudo=False)
    can_ask = fields.Boolean(
        'Can Ask',
        compute='_compute_post_karma_rights', compute_sudo=False)
    can_answer = fields.Boolean(
        'Can Answer',
        compute='_compute_post_karma_rights', compute_sudo=False)
    can_accept = fields.Boolean(
        'Can Accept',
        compute='_compute_post_karma_rights', compute_sudo=False)
    can_edit = fields.Boolean(
        'Can Edit',
        compute='_compute_post_karma_rights', compute_sudo=False)
    can_close = fields.Boolean(
        'Can Close',
        compute='_compute_post_karma_rights', compute_sudo=False)
    can_unlink = fields.Boolean(
        'Can Unlink',
        compute='_compute_post_karma_rights', compute_sudo=False)
    can_upvote = fields.Boolean(
        'Can Upvote',
        compute='_compute_post_karma_rights', compute_sudo=False)
    can_downvote = fields.Boolean(
        'Can Downvote',
        compute='_compute_post_karma_rights', compute_sudo=False)
    can_comment = fields.Boolean(
        'Can Comment',
        compute='_compute_post_karma_rights', compute_sudo=False)
    can_comment_convert = fields.Boolean(
        'Can Convert to Comment',
        compute='_compute_post_karma_rights', compute_sudo=False)
    can_view = fields.Boolean(
        'Can View',
        compute='_compute_post_karma_rights', compute_sudo=False, search='_search_can_view')
    can_display_biography = fields.Boolean(
        "Is the author's biography visible from his post",
        compute='_compute_post_karma_rights', compute_sudo=False)
    can_post = fields.Boolean(
        'Can Automatically be Validated',
        compute='_compute_post_karma_rights', compute_sudo=False)
    can_flag = fields.Boolean(
        'Can Flag',
        compute='_compute_post_karma_rights', compute_sudo=False)
    can_moderate = fields.Boolean(
        'Can Moderate',
        compute='_compute_post_karma_rights', compute_sudo=False)
    can_use_full_editor = fields.Boolean(  # Editor Features: image and links
        'Can Use Full Editor',
        compute='_compute_post_karma_rights', compute_sudo=False)

    follower_ids = fields.Many2many(
        "res.partner",
        "forum_post_follower_rel",
        string="Followers",
        groups="base.group_erp_manager",
    )
    is_follower = fields.Boolean(
        compute="_compute_is_follower",
        inverse="_inverse_is_follower",
        string="Is Follower",
    )

    @api.depends_context('uid')
    @api.depends('follower_ids')
    def _compute_is_follower(self):
        followed = self.sudo().search([
            ('id', 'in', self.ids),
            ('follower_ids', '=', self._get_current_partner().id),
        ])
        (self & followed).is_follower = True  # update record in `self`
        (self - followed).is_follower = False

    def _inverse_is_follower(self):
        partner = self._get_current_partner()
        for post in self:
            if post.is_follower:
                post.sudo().follower_ids |= partner
            else:
                post.sudo().follower_ids -= partner

    def _get_current_partner(self):
        if self.env.user.active:
            return self.env.user.partner_id

        session_info = self.env['ir.http'].get_frontend_session_info()
        return self.env['res.partner'].browse(session_info.get('public_partner_id'))

    @api.constrains('parent_id')
    def _check_parent_id(self):
        if self._has_cycle():
            raise ValidationError(_('You cannot create recursive forum posts.'))

    @api.depends('content')
    def _compute_plain_content(self):
        for post in self:
            post.plain_content = tools.html2plaintext(post.content)[0:500] if post.content else False

    @api.depends('name')
    def _compute_website_url(self):
        self.website_url = False
        for post in self.filtered(lambda post: post.id):
            anchor = f'#answer_{post.id}' if post.parent_id else ''
            post.website_url = f'/forum/{self.env["ir.http"]._slug(post.forum_id)}/{self.env["ir.http"]._slug(post)}{anchor}'

    @api.depends('vote_count', 'forum_id.relevancy_post_vote', 'forum_id.relevancy_time_decay')
    def _compute_relevancy(self):
        for post in self:
            if post.create_date:
                days = (datetime.today() - post.create_date).days
                post.relevancy = math.copysign(1, post.vote_count) * (abs(post.vote_count - 1) ** post.forum_id.relevancy_post_vote / (days + 2) ** post.forum_id.relevancy_time_decay)
            else:
                post.relevancy = 0

    @api.depends_context('uid')
    def _compute_user_vote(self):
        votes = self.env['forum.post.vote'].sudo().search_fetch([('post_id', 'in', self._ids), ('user_id', '=', self.env.uid)], ['vote', 'post_id'])
        mapped_vote = {v.post_id.id: v.vote for v in votes}
        for vote in self:
            vote.user_vote = mapped_vote.get(vote.id, 0)

    @api.depends('vote_ids.vote')
    def _compute_vote_count(self):
        read_group_res = self.env['forum.post.vote']._read_group([('post_id', 'in', self._ids)], ['post_id', 'vote'], ['__count'])
        result = dict.fromkeys(self._ids, 0)
        for post, vote, count in read_group_res:
            result[post.id] += count * int(vote)
        for post in self:
            post.vote_count = result[post.id]

    @api.depends_context('uid')
    @api.depends('favourite_ids')
    def _compute_user_favourite(self):
        for post in self:
            post.user_favourite = post.env.uid in post.favourite_ids.ids

    def _inverse_user_favourite(self):
        for post in self:
            if post.user_favourite:
                post.sudo().favourite_ids |= self.env.user
            else:
                post.sudo().favourite_ids -= self.env.user

    def _search_user_favourite(self, operator, value):
        if operator != 'in' or not isinstance(value, Iterable) or tuple(value) != (True,):
            return NotImplemented
        domain = [('favourite_ids', '=', self.env.user.id)]
        return [('id', 'in', self.sudo()._search(domain))]

    @api.depends('favourite_ids')
    def _compute_favorite_count(self):
        for post in self:
            post.favourite_count = len(post.favourite_ids)

    @api.depends('create_uid', 'parent_id')
    def _compute_self_reply(self):
        for post in self:
            post.self_reply = post.parent_id.create_uid == post.create_uid

    @api.depends('child_ids')
    def _compute_child_count(self):
        for post in self:
            post.child_count = len(post.child_ids)

    @api.depends(
        'create_uid', 'child_ids.create_uid', 'child_ids.is_correct',
        'child_ids.vote_count', 'child_ids.last_activity_date',
    )
    @api.depends_context('uid')
    def _compute_list_answer_ids(self):
        Post = self.env['forum.post']
        Post.flush_model(['parent_id', 'create_uid', 'is_correct', 'vote_count', 'last_activity_date'])
        query = Post._search([('parent_id', 'in', self.ids)])
        table = query.table
        query.add_where(SQL(
            "%s IS DISTINCT FROM (SELECT question.create_uid FROM %s AS question WHERE question.id = %s)",
            table.create_uid, SQL.identifier(Post._table), table.parent_id,
        ))
        # number the answers from the last one in the default order, the id
        # breaking the ties
        reverse_order = SQL(
            "%s, %s DESC", Post._order_to_sql(table, Post._order, reverse=True), table.id,
        )
        rows = self.env.execute_query(SQL(
            """ SELECT parent_id, id FROM (%s) AS answers
                WHERE position <= 4
                ORDER BY parent_id, position DESC """,
            query.select(
                SQL("%s AS parent_id", table.parent_id),
                SQL("%s AS id", table.id),
                SQL("ROW_NUMBER() OVER (PARTITION BY %s ORDER BY %s) AS position",
                    table.parent_id, reverse_order),
            ),
        )) if not query.is_empty() else []
        answer_ids = defaultdict(list)
        for question_id, answer_id in rows:
            answer_ids[question_id].append(answer_id)
        for post in self:
            post.list_answer_ids = Post.browse(answer_ids[post.id])

    @api.depends_context('uid')
    def _compute_uid_has_answered(self):
        answered_ids = {
            question.id
            for [question] in self.env['forum.post']._read_group(
                [('parent_id', 'in', self.ids), ('create_uid', '=', self.env.uid)],
                ['parent_id'],
            )
        }
        for post in self:
            post.uid_has_answered = post.id in answered_ids

    @api.depends('child_ids.is_correct')
    def _compute_has_validated_answer(self):
        for post in self:
            post.has_validated_answer = any(answer.is_correct for answer in post.child_ids)

    @api.depends_context('uid')
    def _compute_post_karma_rights(self):
        user = self.env.user
        is_admin = self.env.su or self.env.user._is_admin()
        # sudoed recordset instead of individual posts so values can be
        # prefetched in bulk
        for post, post_sudo in zip(self, self.sudo()):
            is_creator = post.create_uid == user

            post.karma_accept = post.forum_id.karma_answer_accept_own if post.parent_id.create_uid == user else post.forum_id.karma_answer_accept_all
            post.karma_edit = post.forum_id.karma_edit_own if is_creator else post.forum_id.karma_edit_all
            post.karma_close = post.forum_id.karma_close_own if is_creator else post.forum_id.karma_close_all
            post.karma_unlink = post.forum_id.karma_unlink_own if is_creator else post.forum_id.karma_unlink_all
            post.karma_comment = post.forum_id.karma_comment_own if is_creator else post.forum_id.karma_comment_all
            post.karma_comment_convert = post.forum_id.karma_comment_convert_own if is_creator else post.forum_id.karma_comment_convert_all
            post.karma_flag = post.forum_id.karma_flag

            post.can_ask = is_admin or user.karma >= post.forum_id.karma_ask
            post.can_answer = is_admin or user.karma >= post.forum_id.karma_answer
            post.can_accept = is_admin or user.karma >= post.karma_accept
            post.can_edit = is_admin or user.karma >= post.karma_edit
            post.can_close = is_admin or user.karma >= post.karma_close
            post.can_unlink = is_admin or user.karma >= post.karma_unlink
            post.can_upvote = is_admin or user.karma >= post.forum_id.karma_upvote or post.user_vote == -1
            post.can_downvote = is_admin or user.karma >= post.forum_id.karma_downvote or post.user_vote == 1
            post.can_comment = is_admin or user.karma >= post.karma_comment
            post.can_comment_convert = is_admin or user.karma >= post.karma_comment_convert
            post.can_view = post.can_close or post_sudo.active and (post_sudo.create_uid.karma > 0 or post_sudo.create_uid == user)
            post.can_display_biography = is_admin or (post_sudo.create_uid.karma >= post.forum_id.karma_user_bio and post_sudo.create_uid.website_published)
            post.can_post = is_admin or user.karma >= post.forum_id.karma_post
            post.can_flag = is_admin or user.karma >= post.forum_id.karma_flag
            post.can_moderate = is_admin or user.karma >= post.forum_id.karma_moderate
            post.can_use_full_editor = is_admin or user.karma >= post.forum_id.karma_editor

    def _search_can_view(self, operator, value):
        if operator != 'in' or not isinstance(value, Iterable) or tuple(value) != (True,):
            return NotImplemented

        # Won't impact sitemap, search() in converter is forced as public user
        if self.env.su or self.env.user._is_admin():
            return Domain.TRUE

        sql = SQL("""
            SELECT p.id
            FROM forum_post p
                   LEFT JOIN res_users u ON p.create_uid = u.id
                   LEFT JOIN forum_forum f ON p.forum_id = f.id
            WHERE
                (p.create_uid = %(user_id)s and f.karma_close_own <= %(karma)s)
                or (p.create_uid != %(user_id)s and f.karma_close_all <= %(karma)s)
                or (
                    u.karma > 0
                    and (p.active or p.create_uid = %(user_id)s)
                )
        """, user_id=self.env.user.id, karma=self.env.user.karma)
        return [('id', 'in', sql)]

    # EXTENDS WEBSITE.SEO.METADATA

    def _default_website_meta(self):
        res = super()._default_website_meta()
        res['default_opengraph']['og:title'] = self.name
        res['default_opengraph']['og:description'] = self.plain_content
        res['default_opengraph']['og:image'] = self.env['website'].image_url(self.create_uid, 'image_1024')
        res['default_twitter']['twitter:card'] = 'summary'
        res['default_meta_description'] = self.plain_content
        return res

    # ----------------------------------------------------------------------
    # CRUD
    # ----------------------------------------------------------------------

    def _ensure_parent_can_accept_post(self):
        # Method to call after an operation to ensure that the parent
        # successfully accepts the post according flag and mode.
        for post in self:
            if not post.parent_id:
                continue
            # parent-based check
            if post.parent_id.state == 'flagged':
                raise UserError(_('Posting answer on a [Flagged] question is not possible.'))
            if post.forum_id.mode == 'questions' and \
                post.create_uid in (post.parent_id.child_ids.filtered('active') - post).create_uid:
                raise UserError(_('You can post only one answer.'))

    @api.model_create_multi
    def create(self, vals_list):
        defaults_to_check = self.default_get(['content', 'forum_id'])
        for vals in vals_list:
            content = vals.get('content', defaults_to_check.get('content'))
            if content:
                forum_id = vals.get('forum_id', defaults_to_check.get('forum_id'))
                vals['content'] = self._update_content(content, forum_id)

        posts = super(ForumPost, self.with_context(mail_create_nolog=True)).create(vals_list)

        posts._ensure_parent_can_accept_post()

        for post in posts:
            # deleted or closed questions
            if post.parent_id and (post.parent_id.state == 'close' or post.parent_id.active is False):
                raise UserError(_('Posting answer on a [Deleted] or [Closed] question is not possible.'))
            # karma-based access
            if not post.parent_id and not post.can_ask:
                raise AccessError(_('%d karma required to create a new question.', post.forum_id.karma_ask))
            elif post.parent_id and not post.can_answer:
                raise AccessError(_('%d karma required to answer a question.', post.forum_id.karma_answer))
            if not post.parent_id and not post.can_post:
                post.sudo().state = 'pending'

            # add karma for posting new questions
            if not post.parent_id and post.state == 'active':
                post.create_uid.sudo()._add_karma(post.forum_id.karma_gen_question_new, post, _('Ask a new question'))
        posts.sudo()._notify_state_update()
        return posts

    def unlink(self):
        # if unlinking an answer with accepted answer: remove provided karma
        for post in self:
            if post.is_correct:
                post.create_uid.sudo()._add_karma(post.forum_id.karma_gen_answer_accepted * -1, post, _('The accepted answer is deleted'))
                self.env.user.sudo()._add_karma(post.forum_id.karma_gen_answer_accepted * -1, post, _('Delete the accepted answer'))
        return super().unlink()

    def write(self, vals):
        # fields where security is checked manually
        trusted_keys = ['active', 'is_correct', 'tag_ids', 'is_follower', 'user_favourite']
        if 'forum_id' in vals:
            forum = self.env['forum.forum'].browse(vals['forum_id'])
            forum.check_access('write')
        if 'content' in vals:
            vals['content'] = self._update_content(vals['content'], self.forum_id.id)

        if 'content' in vals or 'name' in vals:
            vals['write_date_content'] = self.env.cr.now()

        tag_ids = False
        if 'tag_ids' in vals:
            tag_ids = set(self.new({'tag_ids': vals['tag_ids']}).tag_ids.ids)

        for post in self:
            if post.state == 'flagged' and not post.can_moderate:
                raise AccessError(_('%d karma required to update a flagged post.', post.forum_id.karma_moderate))
            if 'state' in vals:
                if vals['state'] in ['active', 'close']:
                    if not post.can_close:
                        raise AccessError(_('%d karma required to close or reopen a post.', post.karma_close))
                    trusted_keys += ['state', 'closed_uid', 'closed_date', 'closed_reason_id']
                elif vals['state'] == 'flagged':
                    if not post.can_flag:
                        raise AccessError(_('%d karma required to flag a post.', post.forum_id.karma_flag))
                    trusted_keys += ['state', 'flag_user_id']
            if 'active' in vals:
                if not post.can_unlink:
                    raise AccessError(_('%d karma required to delete or reactivate a post.', post.karma_unlink))
            if 'is_correct' in vals:
                if not post.can_accept:
                    raise AccessError(_('%d karma required to accept or refuse an answer.', post.karma_accept))
                # update karma except for self-acceptance
                mult = 1 if vals['is_correct'] else -1
                if vals['is_correct'] != post.is_correct and post.create_uid.id != self.env.uid:
                    post.create_uid.sudo()._add_karma(post.forum_id.karma_gen_answer_accepted * mult, post,
                                                      _('User answer accepted') if mult > 0 else _('Accepted answer removed'))
                    self.env.user.sudo()._add_karma(post.forum_id.karma_gen_answer_accept * mult, post,
                                                    _('Validate an answer') if mult > 0 else _('Remove validated answer'))
            if tag_ids:
                if set(post.tag_ids.ids) != tag_ids and self.env.user.karma < post.forum_id.karma_edit_retag:
                    raise AccessError(_('%d karma required to retag.', post.forum_id.karma_edit_retag))
            if any(key not in trusted_keys for key in vals) and not post.can_edit:
                raise AccessError(_('%d karma required to edit a post.', post.karma_edit))

        res = super().write(vals)

        self._ensure_parent_can_accept_post()

        # if post content modify, notify followers
        if 'content' in vals or 'name' in vals:
            self._notify_content_update()

        if 'active' in vals:
            domain = Domain('parent_id', 'in', self.ids)
            if vals['active']:
                # answers marked as offensive must stay archived
                domain &= Domain('state', '!=', 'offensive')
            answers = self.env['forum.post'].with_context(active_test=False).search(domain)
            if answers:
                answers.write({'active': vals['active']})
        return res

    def _get_access_action(self, access_uid=None, force_website=False):
        """ Instead of the classic form view, redirect to the post on the website directly """
        self.ensure_one()
        if not force_website and not self.state == 'active':
            return super()._get_access_action(access_uid=access_uid, force_website=force_website)
        return {
            'type': 'ir.actions.act_url',
            'url': '/forum/%s/%s' % (self.forum_id.id, self.id),
            'target': 'self',
            'target_type': 'public',
            'res_id': self.id,
        }

    @api.ondelete(at_uninstall=False)
    def _unlink_if_enough_karma(self):
        for post in self:
            if not post.can_unlink:
                raise AccessError(_('%d karma required to unlink a post.', post.karma_unlink))

    def _update_content(self, content, forum_id):
        forum = self.env['forum.forum'].browse(forum_id)
        if content:
            content = add_seo_rels_to_links(content, forum.get_base_url())

        if self.env.user.karma < forum.karma_editor:
            filter_regexp = r'(<img.*?>)|(<a[^>]*?href[^>]*?>)|(<[a-z|A-Z]+[^>]*style\s*=\s*[\'"][^\'"]*\s*background[^:]*:[^url;]*url)'
            content_match = re.search(filter_regexp, content, re.I)
            if content_match:
                raise AccessError(_('%d karma required to post an image or link.', forum.karma_editor))
        return content

    # ----------------------------------------------------------------------
    # BUSINESS
    # ----------------------------------------------------------------------

    def _post_comment(self, comment):
        """Post a comment on the given post question.

        :param comment: The content of the comment
        """
        self.ensure_one()
        message = self.env['forum.post.comment'].create({
            'body': tools.mail.plaintext2html(comment),
            'post_id': self.id,
        })
        message._notify_followers()
        question = self.parent_id or self
        question._update_last_activity()
        self.is_follower = True

    def _post_notification(self, subject, body, partners, subtype_xmlid):
        """Notify the list of partners."""
        self.ensure_one()
        if not partners:
            return

        self.env['mail.thread'].with_context(email_notification_force_header=True).sudo().message_notify(
            email_from=self.env['forum.post']._notify_get_email_from(),
            body=body,
            subject=subject,
            model=self._name,
            res_id=self.id,
            partner_ids=partners.ids,
            subtype_xmlid=subtype_xmlid,
            notify_author_mention=False,
        )

    @api.model
    def _notify_get_email_from(self):
        """Build the email from field used for forum notification.

        Return `"User Name" <notification@domain.com>`,
        to not leak the email of the user.
        """
        email_from = email_normalize(self.env['ir.mail_server']._get_default_from_address())
        if not email_from:
            # no mail server configured, return False and let the notification fail
            return False
        return formataddr((self.env.user.name, email_from))

    def _notify_content_update(self):
        for post in self:
            if post.parent_id:
                body, subtype_xmlid = _('Answer Edited'), 'website_forum.mt_answer_edit'
                partner_ids_sudo = post.sudo().follower_ids | post.sudo().parent_id.follower_ids
            else:
                body, subtype_xmlid = _('Question Edited'), 'website_forum.mt_question_edit'
                partner_ids_sudo = post.sudo().follower_ids

            post._post_notification(
                subject=post.name,
                body=body,
                partners=partner_ids_sudo,
                subtype_xmlid=subtype_xmlid,
            )

    def _notify_state_update(self):
        for post in self:
            tag_partners = post.tag_ids.follower_ids
            partners = self.env['res.partner']

            if post.state == 'active' and post.parent_id:
                template = 'website_forum.forum_post_template_new_answer'
                subject = post.parent_id.name
                partners = tag_partners | post.parent_id.follower_ids
                subtype_xmlid = 'website_forum.mt_answer_new'

            elif post.state == 'active' and not post.parent_id:
                template = 'website_forum.forum_post_template_new_question'
                subject = post.name
                partners = tag_partners
                subtype_xmlid = 'website_forum.mt_question_new'

            elif post.state == 'pending' and not post.parent_id:
                # Require validation
                partners = post.sudo().follower_ids | tag_partners
                partners = partners.filtered(
                    lambda partner:
                        partner.user_ids
                        and any(user.karma >= post.forum_id.karma_moderate for user in partner.user_ids)
                        and partner.user_ids != self.env.user
                )
                template = 'website_forum.forum_post_template_validation'
                subject = post.name
                subtype_xmlid = 'website_forum.mt_ask_validation'

            if not partners:
                continue

            body_html = self.env['mail.render.mixin']._render_template_qweb_view(
                template,
                post._name,
                post.ids,
            )[post.id]
            post._post_notification(
                subject=subject,
                body=body_html,
                partners=partners,
                subtype_xmlid=subtype_xmlid,
            )

        return True

    def reopen(self):
        if any(post.parent_id or post.state != 'close' or not post.can_close for post in self):
            return False

        reason_offensive = self.env.ref('website_forum.reason_7')
        reason_spam = self.env.ref('website_forum.reason_8')
        for post in self:
            if post.closed_reason_id in (reason_offensive, reason_spam):
                _logger.info('Upvoting user <%s>, reopening spam/offensive question',
                             post.create_uid)

                karma = post.forum_id.karma_gen_answer_flagged
                if post.closed_reason_id == reason_spam:
                    # If first post, increase the karma to add
                    count_post = post.search_count([('parent_id', '=', False), ('forum_id', '=', post.forum_id.id), ('create_uid', '=', post.create_uid.id)])
                    if count_post == 1:
                        karma *= 10
                post.create_uid.sudo()._add_karma(karma * -1, post, _('Reopen a banned question'))

        self.sudo().write({'state': 'active'})

    def close(self, reason_id):
        if any(post.parent_id for post in self):
            return False

        reason_offensive = self.env.ref('website_forum.reason_7').id
        reason_spam = self.env.ref('website_forum.reason_8').id
        if reason_id in (reason_offensive, reason_spam):
            for post in self:
                _logger.info('Downvoting user <%s> for posting spam/offensive contents',
                             post.create_uid)
                karma = post.forum_id.karma_gen_answer_flagged
                if reason_id == reason_spam:
                    # If first post, increase the karma to remove
                    count_post = post.search_count([('parent_id', '=', False), ('forum_id', '=', post.forum_id.id), ('create_uid', '=', post.create_uid.id)])
                    if count_post == 1:
                        karma *= 10
                message = (
                    _('Post is closed and marked as spam')
                    if reason_id == reason_spam else
                    _('Post is closed and marked as offensive content')
                )
                post.create_uid.sudo()._add_karma(karma, post, message)

        self.write({
            'state': 'close',
            'closed_uid': self.env.uid,
            'closed_date': datetime.today().strftime(tools.DEFAULT_SERVER_DATETIME_FORMAT),
            'closed_reason_id': reason_id,
        })
        return True

    def validate(self):
        for post in self:
            if not post.can_moderate:
                raise AccessError(_('%d karma required to validate a post.', post.forum_id.karma_moderate))
            # if state == pending, no karma previously added for the new question
            if post.state == 'pending':
                post.create_uid.sudo()._add_karma(
                    post.forum_id.karma_gen_question_new,
                    post,
                    _('Ask a question'),
                )
            post.write({
                'state': 'active',
                'active': True,
                'moderator_id': self.env.user.id,
            })
            post.sudo()._notify_state_update()
        return True

    def _refuse(self):
        for post in self:
            if not post.can_moderate:
                raise AccessError(_('%d karma required to refuse a post.', post.forum_id.karma_moderate))
            post.moderator_id = self.env.user
        return True

    def _flag(self):
        res = []
        to_flag = self.browse()
        for post in self:
            if not post.can_flag:
                raise AccessError(_('%d karma required to flag a post.', post.forum_id.karma_flag))
            if post.state == 'flagged':
                res.append({'error': 'post_already_flagged'})
            elif post.state == 'active':
                to_flag |= post
                res.append(
                    post.can_moderate and
                    {'success': 'post_flagged_moderator'} or
                    {'success': 'post_flagged_non_moderator'}
                )
            else:
                res.append({'error': 'post_non_flaggable'})

        if to_flag:
            to_flag.write({'state': 'flagged', 'flag_user_id': self.env.user.id})

        return res

    def _mark_as_offensive(self, reason_id):
        for post in self:
            if not post.can_moderate:
                raise AccessError(_('%d karma required to mark a post as offensive.', post.forum_id.karma_moderate))
            # remove some karma
            _logger.info('Downvoting user <%s> for posting spam/offensive contents', post.create_uid)
            post.create_uid.sudo()._add_karma(post.forum_id.karma_gen_answer_flagged, post, _('Downvote for posting offensive contents'))
            # TODO: potential bottleneck, could be done in batch
            post.write({
                'state': 'offensive',
                'moderator_id': self.env.user.id,
                'closed_date': fields.Datetime.now(),
                'closed_reason_id': reason_id,
                'active': False,
            })
        return True

    def mark_as_offensive_batch(self, key, values):
        spams = self.browse()
        if key == 'create_uid':
            spams = self.filtered(lambda x: x.create_uid.id in values)
        elif key == 'country_id':
            spams = self.filtered(lambda x: x.create_uid.country_id.id in values)
        elif key == 'post_id':
            spams = self.filtered(lambda x: x.id in values)

        reason_id = self.env.ref('website_forum.reason_8').id
        _logger.info('User %s marked as spams (in batch): %s' % (self.env.uid, spams))
        return spams._mark_as_offensive(reason_id)

    def vote(self, upvote=True):
        self.ensure_one()
        Vote = self.env['forum.post.vote']
        existing_vote = Vote.search([('post_id', '=', self.id), ('user_id', '=', self.env.uid)])
        new_vote_value = '1' if upvote else '-1'
        if existing_vote:
            if upvote:
                new_vote_value = '0' if existing_vote.vote == '-1' else '1'
            else:
                new_vote_value = '0' if existing_vote.vote == '1' else '-1'
            existing_vote.vote = new_vote_value
        else:
            Vote.create({'post_id': self.id, 'vote': new_vote_value})
        return {'vote_count': self.vote_count, 'user_vote': new_vote_value}

    def convert_answer_to_comment(self):
        """Convert an answer to a comment."""
        self.ensure_one()
        if not self.parent_id:
            raise UserError(_("Cannot convert a question to a comment"))

        # karma-based action check: use the post field that computed own/all value
        if not self.can_comment_convert:
            raise AccessError(_('%d karma required to convert an answer to a comment.', self.karma_comment_convert))

        message = self.env['forum.post.comment'].with_user(self.sudo().create_uid).sudo().create({
            'body': tools.html_sanitize(self.content, sanitize_attributes=True, strip_style=True, strip_classes=True),
            'post_id': self.parent_id.id,
        })
        message._notify_followers(subject=_('Answer converted to comment in "%s"', self.parent_id.name))

        # unlink the original answer, using SUPERUSER_ID to avoid karma issues
        self.sudo().unlink()
        return message

    def unlink_comment(self, comment):
        self.ensure_one()

        user_karma = self.env.user.karma
        if comment.post_id != self:
            return

        # karma-based action check: must check the message's author to know if own or all
        karma_required = (
            self.forum_id.karma_comment_unlink_own
            if comment.create_uid == self.env.user
            else self.forum_id.karma_comment_unlink_all
        )
        if user_karma < karma_required:
            raise AccessError(_('%d karma required to delete a comment.', karma_required))
        comment.sudo().unlink()

    def _set_viewed(self):
        self.ensure_one()
        return sql.increment_fields_skiplock(self, 'views')

    def _update_last_activity(self):
        self.ensure_one()
        return self.sudo().write({'last_activity_date': fields.Datetime.now()})

    # ----------------------------------------------------------------------
    # WEBSITE
    # ----------------------------------------------------------------------

    def _get_breadcrumb_items(self, is_detail_page=False):
        items = super()._get_breadcrumb_items(is_detail_page)
        forum_slug = self.env['ir.http']._slug(self.forum_id)
        items.extend([
            (self.env._("Forums"), '/forum'),
            (self.forum_id.name, f'/forum/{forum_slug}'),
        ])
        if is_detail_page:
            items.append((self.name, self.website_url))
        return items

    def _prepare_jsonld_vals(self):
        self.ensure_one()
        if self.parent_id:
            return self._prepare_reply_jsonld_vals()
        return self._prepare_question_jsonld_vals()

    def _prepare_question_jsonld_vals(self):
        post_url = self._get_localized_absolute_url()
        vals = {
            '@type': 'Question',
            '@id': f'{post_url}/#question',
            'name': self.name,
            'answerCount': self.child_count,
            'upvoteCount': self.vote_count,
            'datePublished': self._to_iso_datetime(self.create_date),
            'url': post_url,
            'author': {'@type': 'Person', 'name': self.create_uid.name},
        }
        if self.plain_content:
            vals['text'] = self.plain_content
        if date_modified := self._to_iso_datetime(self.write_date_content):
            vals['dateModified'] = date_modified
        return vals

    def _prepare_reply_jsonld_vals(self, schema_type='Answer'):
        post_url = self._get_localized_absolute_url()
        vals = {
            '@type': schema_type,
            '@id': f'{post_url}/#{schema_type.lower()}-{self.id}',
            'upvoteCount': self.vote_count,
            'datePublished': self._to_iso_datetime(self.create_date),
            'url': post_url,
            'author': {'@type': 'Person', 'name': self.create_uid.name},
        }
        if self.plain_content:
            vals['text'] = self.plain_content
        if date_modified := self._to_iso_datetime(self.write_date_content):
            vals['dateModified'] = date_modified
        return vals

    def _build_qapage_jsonld_vals(self):
        self.ensure_one()
        if self.parent_id:
            return {}
        Post = self.env['forum.post']
        domain = Domain('parent_id', '=', self.id) & Domain('state', '!=', 'flagged')
        correct_post = Post.search(domain & Domain('is_correct', '=', True), limit=1)
        suggested_posts = Post.search(domain & Domain('is_correct', '=', False), limit=5)
        if not correct_post and not suggested_posts:
            return {}
        main_entity = self._prepare_question_jsonld_vals()
        if correct_post:
            main_entity['acceptedAnswer'] = correct_post._prepare_reply_jsonld_vals()
        if suggested_posts:
            main_entity['suggestedAnswer'] = [
                post._prepare_reply_jsonld_vals() for post in suggested_posts
            ]
        return {'@type': 'QAPage', 'mainEntity': main_entity}

    def _build_discussionforumposting_jsonld_vals(self):
        self.ensure_one()
        if self.parent_id:
            return {}
        post_url = self._get_localized_absolute_url()
        vals = {
            '@type': 'DiscussionForumPosting',
            '@id': f'{post_url}/#discussionforumposting',
            'headline': self.name,
            'text': self.plain_content or self.name,
            'commentCount': self.child_count,
            'datePublished': self._to_iso_datetime(self.create_date),
            'url': post_url,
            'author': {'@type': 'Person', 'name': self.create_uid.name},
        }
        if date_modified := self._to_iso_datetime(self.write_date_content):
            vals['dateModified'] = date_modified
        replies = self.env['forum.post'].search(
            [('parent_id', '=', self.id), ('state', '!=', 'flagged')], limit=5,
        )
        if replies:
            vals['comment'] = [
                reply._prepare_reply_jsonld_vals('Comment')
                for reply in replies
            ]
        return vals

    def _get_jsonld_dict(self, is_detail_page=False):
        schemas = super()._get_jsonld_dict(is_detail_page)
        if is_detail_page:
            if self.forum_id.mode == 'discussions':
                if posting := self._build_discussionforumposting_jsonld_vals():
                    schemas.append(posting)
            elif self.forum_id.mode == 'questions':
                if qapage := self._build_qapage_jsonld_vals():
                    schemas.append(qapage)
        elif self:
            schemas.append(self._build_collectionpage_jsonld_vals(
                self.forum_id.name, self.forum_id.website_url, self,
            ))
        return schemas

    def go_to_website(self):
        self.ensure_one()
        if not self.website_url:
            return False
        return self.env['website'].get_client_action(self.website_url)

    @api.model
    def _search_get_detail(self, website, order, options):
        search_fields = ['name', 'tag_ids.name']
        fetch_fields = ['id', 'name', 'website_url']
        mapping = {
            'name': {'name': 'name', 'type': 'text', 'match': True},
            'website_url': {'name': 'website_url', 'type': 'text', 'truncate': False},
            'search_item_metadata': {'name': 'created_by', 'type': 'text', 'truncate': False, 'match': True},
            'image_url': {'name': 'image_url', 'type': 'html'},
            'tags': {'name': 'tag_ids', 'type': 'tags', 'match': True},
        }

        domain = website.website_domain()
        domain &= Domain('state', '=', 'active') & Domain('can_view', '=', True)
        include_answers = options.get('include_answers', False)
        if not include_answers:
            domain &= Domain('parent_id', '=', False)
        forum = options.get('forum')
        if forum:
            domain &= Domain('forum_id', '=', self.env['ir.http']._unslug(forum)[1])
        tags = options.get('tag')
        if tags:
            domain &= Domain('tag_ids', 'in', [self.env['ir.http']._unslug(tag)[1] for tag in tags.split(',')])
        filters = options.get('filters')
        if filters == 'unanswered':
            domain &= Domain('child_ids', '=', False)
        elif filters == 'solved':
            domain &= Domain('has_validated_answer', '=', True)
        elif filters == 'unsolved':
            domain &= Domain('has_validated_answer', '=', False)
        user = self.env.user
        my = options.get('my')
        create_uid = user.id if my == 'mine' else options.get('create_uid')
        if create_uid:
            domain &= Domain('create_uid', '=', create_uid)
        if my == 'followed':
            domain &= Domain('message_partner_ids', '=', user.partner_id.id)
        elif my == 'tagged':
            domain &= Domain('tag_ids.message_partner_ids', '=', user.partner_id.id)
        elif my == 'favourites':
            domain &= Domain('user_favourite', '=', True)
        elif my == 'upvoted':
            domain &= Domain('vote_ids.user_id', '=', user.id)

        # 'sorting' from the form's "Order by" overrides order during auto-completion
        order = options.get('sorting', order)
        if 'is_published' in order:
            parts = [part for part in order.split(',') if 'is_published' not in part]
            order = ','.join(parts)

        return {
            'model': 'forum.post',
            'base_domain': [domain],
            'search_fields': search_fields,
            'fetch_fields': fetch_fields,
            'mapping': mapping,
            'icon': 'forum',
            'order': order,
            'group_name': self.env._("Forum Post"),
            'sequence': 110,
        }

    def _search_render_results(self, fetch_fields, mapping, icon, limit):
        results_data = super()._search_render_results(fetch_fields, mapping, icon, limit)
        for post, data in zip(self, results_data):
            data['search_item_metadata'] = post.create_uid.name
            data['tag_ids'] = post.tag_ids.read(['name'])
            data['image_url'] = self.env['website'].image_url(post.create_uid, 'avatar_128')
        return results_data

    def _get_answers_domain(self):
        """Return the domain of the answers of this question shown to the
        current user: flagged answers are only shown to moderators."""
        self.ensure_one()
        domain = Domain('parent_id', '=', self.id)
        if not self.can_moderate:
            domain &= Domain('state', '!=', 'flagged')
        return domain

    def _get_answers_page(self, page=1, limit=20):
        """Return the answers of the given page of this question, and the
        number of answers on all pages."""
        domain = self._get_answers_domain()
        Post = self.env['forum.post']
        answers = Post.search(domain, offset=(page - 1) * limit, limit=limit)
        return answers, Post.search_count(domain)

    def _get_answer_page(self, limit=20):
        """Return the number of the page of its question where this answer is
        shown, 1 when it is not shown."""
        self.ensure_one()
        answer_ids = self.env['forum.post'].search(self.parent_id._get_answers_domain()).ids
        if self.id not in answer_ids:
            return 1
        return answer_ids.index(self.id) // limit + 1

    def _get_uid_answer(self):
        """Return the first answer of the current user to this question, if any."""
        self.ensure_one()
        return self.env['forum.post'].search(
            [('parent_id', '=', self.id), ('create_uid', '=', self.env.uid)], limit=1,
        )

    def _get_answer_author_ids(self):
        """Return the ids of the users who answered this question."""
        self.ensure_one()
        return {
            author.id
            for [author] in self.env['forum.post']._read_group(
                [('parent_id', '=', self.id)], ['create_uid'],
            )
        }

    def _get_related_posts(self, limit=5):
        """Return at most a list of {limit} posts related to the main post, based on tag
        Jaccard similarity. It computes similarity of sets based on ratio of sets
        intersection divided by sets union (and thus varies from 0 to 1, 1 being
        identical sets)."""

        self.ensure_one()

        if not self.tag_ids:
            return self.env['forum.post']
        # Jaccard Similarity
        # Formula: J(A,B) = |A ∩ B| / |A ∪ B|  # noqa: RUF003
        #                 = |A ∩ B| / (|A| + |B| - |A ∩ B|)
        #  A = set of tags of the current post
        #  B = set of tags of the candidate post
        # |S| = size of the set S
        self.env.cr.execute(SQL(
            """
            WITH candidates AS (
                -- intersection: posts that share at least one tag with the current post
                SELECT forum_post_id, COUNT(forum_tag_id) AS intersection_count
                  FROM forum_tag_rel
                 WHERE forum_tag_id = ANY(%(tag_ids)s)
                   AND forum_post_id != %(current_post_id)s
              GROUP BY forum_post_id
            )
            SELECT p.id,
                (c.intersection_count::DECIMAL /
                (
                    -- union: |A| + |B| - |A ∩ B|
                    cardinality(%(tag_ids)s) +                                      -- |A|
                    (SELECT COUNT(*) FROM forum_tag_rel WHERE forum_post_id = p.id) -- |B|
                    - c.intersection_count                                          -- |A ∩ B|
                )::DECIMAL) AS similarity
            FROM candidates c
            JOIN forum_post p
              ON p.id = c.forum_post_id
        ORDER BY similarity DESC, p.last_activity_date DESC
           LIMIT %(limit)s;
        """, current_post_id=self.id, tag_ids=self.tag_ids.ids, limit=limit))

        result = self.env.cr.dictfetchall()
        return self.browse([r["id"] for r in result])
