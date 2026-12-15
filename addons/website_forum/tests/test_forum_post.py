from odoo import fields, Command
from odoo.exceptions import UserError

from odoo.addons.website_forum.tests.common import KARMA, TestForumCommon


class TestForumPost(TestForumCommon):

    def test_get_related_posts(self):
        """Test the method returns 5 related posts based on tag similarity."""
        # Create forum posts and associate them tags
        forum_tags = self.env['forum.tag'].create([{
                'name': f'tag_{i}',
                'forum_id': self.forum.id,
            }
            for i in range(10)])
        forum_posts = self.env['forum.post'].create([{
                    'content': 'A post ...',
                    'forum_id': self.forum.id,
                    'name': 'Post...',
                    'tag_ids': forum_tags[:i],
                    'last_activity_date': fields.Datetime.subtract(fields.Datetime.now(), days=i)
                }
                for i in range(len(forum_tags) + 1)  # 11 posts with 0 to 10 tags
            ])
        # First post (no tags), should return an empty record set
        self.assertFalse(forum_posts[0].tag_ids)
        self.assertEqual(forum_posts[0]._get_related_posts(), self.env['forum.post'])
        # Second post, most similar posts should be the 5 following posts
        self.assertEqual(forum_posts[1]._get_related_posts(), forum_posts[2:7])
        # Last post, most similar posts should be the 5 preceding posts in descending order
        self.assertEqual(forum_posts[-1]._get_related_posts(),
                            forum_posts[len(forum_posts) - 6: -1][::-1])
        # A post with a unique tag, should return an empty record set
        self.assertEqual(self.post.tag_ids.post_ids, self.post)
        self.assertEqual(forum_posts[0]._get_related_posts(), self.env['forum.post'])
        # Related posts with the same list of tags are sorted by last activity date in descending order
        forum_posts.write({'tag_ids': forum_tags.ids})
        self.assertEqual(forum_posts[0]._get_related_posts(), forum_posts[1:6])
        self.assertEqual(forum_posts[-1]._get_related_posts(), forum_posts[:5])

    def test_prevent_multiple_answers_questions_mode(self):
        Post = self.env['forum.post']
        self.forum.mode = 'questions'
        self.user_employee.karma = KARMA['ans']

        Post.with_user(self.user_employee).create({
            'name': "A0",
            'forum_id': self.forum.id,
            'parent_id': self.post.id,
        })
        with self.assertRaises(UserError):
            Post.with_user(self.user_employee).create({
                'name': "A1",
                'forum_id': self.forum.id,
                'parent_id': self.post.id,
            })

        # Try create a post and then change the parent
        answer = Post.with_user(self.user_employee).create({
            'name': "A1",
            'forum_id': self.forum.id,
        })
        with self.assertRaises(UserError):
            answer.parent_id = self.post

    def test_prevent_update_flagged_post(self):
        Post = self.env['forum.post']
        self.post.state = 'flagged'
        self.user_employee.karma = KARMA['ans']

        # Cannot update flagged post
        with self.assertRaises(UserError):
            self.post.with_user(self.user_employee).write({'content': 'Test update'})

        # Cannot post answer on flagged post
        with self.assertRaises(UserError):
            Post.with_user(self.user_employee).create({
                'name': "A0",
                'forum_id': self.forum.id,
                'parent_id': self.post.id,
            })

        # Try create a post and then change the parent
        answer = Post.with_user(self.user_employee).create({
            'name': "A0",
            'forum_id': self.forum.id,
        })
        with self.assertRaises(UserError):
            answer.parent_id = self.post

    def test_validate_flagged_post_with_offensive_answer(self):
        Post = self.env['forum.post']
        self.forum.mode = 'questions'
        # keep enough karma to answer after the offensive penalty
        self.user_employee.karma = KARMA['ans'] - KARMA['gen_ans_flag']
        self.user_portal.karma = KARMA['flag']
        self.user_employee_2.karma = KARMA['moderate']

        offensive_answer = Post.with_user(self.user_employee).create({
            'name': "A0",
            'forum_id': self.forum.id,
            'parent_id': self.post.id,
        })
        offensive_answer.with_user(self.user_employee_2)._mark_as_offensive(
            self.env.ref('website_forum.reason_8').id)
        self.assertFalse(offensive_answer.active)

        # The user can answer again since the offensive answer is archived
        answer = Post.with_user(self.user_employee).create({
            'name': "A1",
            'forum_id': self.forum.id,
            'parent_id': self.post.id,
        })
        answer.with_user(self.user_admin).is_correct = True

        self.post.with_user(self.user_portal)._flag()
        self.assertEqual(self.post.state, 'flagged')

        # Marking the question as legitimate must not restore the offensive answer
        self.post.with_user(self.user_employee_2).validate()
        self.assertEqual(self.post.state, 'active')
        self.assertTrue(answer.active)
        self.assertFalse(offensive_answer.active)
        self.assertEqual(offensive_answer.state, 'offensive')

        offensive_question = Post.create({
            'name': "Q1",
            'forum_id': self.forum.id,
            'child_ids': [Command.create({'name': "A2", 'forum_id': self.forum.id})]
        })
        offensive_question_answer = offensive_question.child_ids
        offensive_question.with_user(self.user_employee_2)._mark_as_offensive(
            self.env.ref('website_forum.reason_8').id)
        self.assertFalse(offensive_question_answer.active)

        # Unarchiving the forum must restore neither offensive posts nor the
        # answers of offensive questions
        self.forum.active = False
        self.forum.active = True
        self.assertTrue(self.post.active)
        self.assertTrue(answer.active)
        self.assertFalse(offensive_answer.active)
        self.assertFalse(offensive_question.active)
        self.assertFalse(offensive_question_answer.active)

    def test_add_seo_rels_to_new_posts_created_by_users(self):
        self.user_employee.karma = KARMA['post']
        post = self.env['forum.post'].with_user(self.user_employee).create({
            'content': 'hello <a href="https://example.com">world</a>',
            'forum_id': self.forum.id,
        })

        self.assertEqual(post['content'], '<p>hello <a href="https://example.com" rel="nofollow noopener noreferrer ugc">world</a></p>')

    def test_add_seo_rels_only_to_links_to_other_websites(self):
        website, other_website = self.env['website'].create([
            {'name': 'My Website', 'domain': 'https://my-website.com'},
            {'name': 'Other Website', 'domain': 'https://other-website.com'},
        ])
        self.forum.website_id = website
        self.user_employee.karma = KARMA['post']
        post = self.env['forum.post'].with_user(self.user_employee).create({
            'content': '<p><a href="https://my-website.com/shop">A</a> <a href="https://other-website.com/shop">B</a></p>',
            'forum_id': self.forum.id,
        })

        self.assertEqual(
            post.content,
            '<p><a href="https://my-website.com/shop">A</a> '
            '<a href="https://other-website.com/shop" rel="nofollow noopener noreferrer ugc">B</a></p>',
        )

        self.forum.website_id = other_website
        post.with_user(self.user_employee).content = '<p><a href="https://my-website.com/shop">A</a></p>'

        self.assertEqual(post.content, '<p><a href="https://my-website.com/shop" rel="nofollow noopener noreferrer ugc">A</a></p>')

    def test_answer_lookups(self):
        Post = self.env['forum.post']
        self.user_employee.karma = KARMA['ans']
        other_question = Post.create({'name': 'Other question', 'forum_id': self.forum.id})
        employee_answer = Post.with_user(self.user_employee).create({
            'name': 'Employee answer',
            'forum_id': self.forum.id,
            'parent_id': other_question.id,
        })
        questions = self.post | other_question

        self.assertEqual(questions.mapped('uid_has_answered'), [True, False])
        self.assertEqual(
            questions.with_user(self.user_employee).mapped('uid_has_answered'), [False, True])

        self.assertEqual(self.post._get_uid_answer(), self.answer)
        self.assertFalse(other_question._get_uid_answer())
        self.assertFalse(self.post.with_user(self.user_employee)._get_uid_answer())
        self.assertEqual(
            other_question.with_user(self.user_employee)._get_uid_answer(), employee_answer)

        self.assertEqual(self.post._get_answer_author_ids(), {self.answer.create_uid.id})
        self.assertEqual(other_question._get_answer_author_ids(), {self.user_employee.id})

    def test_jsonld_answers(self):
        """The structured data lists the accepted answer and the first 5 other
        answers, without flagged answers."""
        self.forum.mode = 'discussions'
        now = fields.Datetime.now()
        answers = self.env['forum.post'].create([{
            'name': f'Answer {i}',
            'forum_id': self.forum.id,
            'parent_id': self.post.id,
            'last_activity_date': fields.Datetime.subtract(now, days=i + 1),
        } for i in range(9)])
        (self.answer | answers[:2]).state = 'flagged'
        answers[5].is_correct = True

        self.assertEqual(self.post._build_discussionforumposting_jsonld_vals()['comment'], [
            answer._prepare_reply_jsonld_vals('Comment')
            for answer in answers[5] | answers[2:5] | answers[6]
        ])

        self.forum.mode = 'questions'
        main_entity = self.post._build_qapage_jsonld_vals()['mainEntity']
        self.assertEqual(main_entity['acceptedAnswer'], answers[5]._prepare_reply_jsonld_vals())
        self.assertEqual(main_entity['suggestedAnswer'], [
            answer._prepare_reply_jsonld_vals() for answer in answers[2:5] | answers[6:8]
        ])

    def test_list_answer_ids(self):
        """The answers shown in question lists are the last 4 answers, not
        written by the author of the question, as the template used to read
        them from child_ids."""
        Post = self.env['forum.post']
        self.forum.mode = 'discussions'
        self.user_employee.karma = KARMA['ans']
        other_question, unanswered_question = Post.create([
            {'name': 'Other question', 'forum_id': self.forum.id},
            {'name': 'Unanswered question', 'forum_id': self.forum.id},
        ])
        now = fields.Datetime.now()
        dates = [fields.Datetime.subtract(now, minutes=minutes) for minutes in (1, 2, 3, 3, 3, 4, 5)]
        answers = Post.with_user(self.user_employee).create([{
            'name': f'Answer {i}',
            'forum_id': self.forum.id,
            'parent_id': self.post.id,
            'last_activity_date': date,
        } for i, date in enumerate(dates)] + [{
            'name': f'Other answer {i}',
            'forum_id': self.forum.id,
            'parent_id': other_question.id,
        } for i in range(2)])
        answers[5].sudo().is_correct = True
        self.env['forum.post.vote'].create({
            'post_id': answers[6].id, 'user_id': self.user_employee_2.id, 'vote': '1',
        })
        questions = self.post | other_question | unanswered_question
        self.env.invalidate_all()
        expected = [
            question.child_ids.filtered(lambda a: a.create_uid != question.create_uid)[-4:]
            for question in questions
        ]
        self.env.invalidate_all()

        self.assertEqual(questions.mapped('list_answer_ids'), expected[0] | expected[1])
        for question, question_expected in zip(questions, expected):
            self.assertEqual(question.list_answer_ids, question_expected)
        self.assertNotIn(self.answer, questions.list_answer_ids)
        self.assertEqual(len(self.post.list_answer_ids), 4)
