from odoo import Command
from odoo.exceptions import MissingError
from odoo.tests.common import tagged

from .test_domain_expression import TransactionExpressionCase


@tagged('at_install', '-post_install')
class One2manyCase(TransactionExpressionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Line = cls.env["test_orm.multi.line"]
        cls.multi = cls.env["test_orm.multi"].create({
            "name": "What is up?",
        })

        # data for One2many with inverse field Integer
        cls.Edition = cls.env["test_orm.creativework.edition"]
        cls.Book = cls.env["test_orm.creativework.book"]
        cls.Movie = cls.env["test_orm.creativework.movie"]

        book_model_id = cls.env['ir.model'].search([('model', '=', cls.Book._name)]).id
        movie_model_id = cls.env['ir.model'].search([('model', '=', cls.Movie._name)]).id

        books_data = (
            ('Imaginary book', ()),
            ('Another imaginary book', ()),
            ('Nineteen Eighty Four', ('First edition', 'Fourth Edition')),
        )

        movies_data = (
            ('The Gold Rush', ('1925 (silent)', '1942')),
            ('Imaginary movie', ()),
            ('Another imaginary movie', ()),
        )

        for name, editions in books_data:
            book_id = cls.Book.create({'name': name}).id
            for edition in editions:
                cls.Edition.create({'res_model_id': book_model_id, 'name': edition, 'res_id': book_id})

        for name, editions in movies_data:
            movie_id = cls.Movie.create({'name': name}).id
            for edition in editions:
                cls.Edition.create({'res_model_id': movie_model_id, 'name': edition, 'res_id': movie_id})

    def operations(self):
        """Run operations on o2m fields to check all works fine."""
        # Check the lines first
        self.assertItemsEqual(
            self.multi.lines.mapped('name'),
            [str(i) for i in range(10)])
        # Modify the first line and drop the last one
        self.multi.lines[0].name = "hello"
        self.multi.lines = self.multi.lines[:-1]
        self.assertEqual(len(self.multi.lines), 9)
        self.assertIn("hello", self.multi.lines.mapped('name'))
        if not self.multi.id:
            return
        # Invalidate the cache and check again; this crashes if the value
        # of self.multi.lines in cache contains new records
        self.env.invalidate_all()
        self.assertEqual(len(self.multi.lines), 9)
        self.assertIn("hello", self.multi.lines.mapped('name'))

    def test_new_one_by_one(self):
        """Check lines created with ``new()`` and appended one by one."""
        for name in range(10):
            self.multi.lines |= self.Line.new({"name": str(name)})
        self.operations()

    def test_new_single(self):
        """Check lines created with ``new()`` and added in one step."""
        self.multi.lines = self.Line.browse(
            [self.Line.new({"name": str(name)}).id for name in range(10)],
        )
        self.operations()

    def test_create_one_by_one(self):
        """Check lines created with ``create()`` and appended one by one."""
        for name in range(10):
            self.multi.lines |= self.Line.create({"name": str(name)})
        self.operations()

    def test_create_single(self):
        """Check lines created with ``create()`` and added in one step."""
        self.multi.lines = self.Line.browse(
            [self.Line.create({"name": str(name)}).id for name in range(10)],
        )
        self.operations()

    def test_rpcstyle_one_by_one(self):
        """Check lines created with RPC style and appended one by one."""
        for name in range(10):
            self.multi.lines = [Command.create({"name": str(name)})]
        self.operations()

    def test_rpcstyle_one_by_one_on_new(self):
        self.multi = self.env["test_orm.multi"].new({
            "name": "What is up?",
        })
        for name in range(10):
            self.multi.lines = [Command.create({"name": str(name)})]
        self.operations()

    def test_rpcstyle_single(self):
        """Check lines created with RPC style and added in one step"""
        self.multi.lines = [Command.create({'name': str(name)}) for name in range(10)]
        self.operations()

    def test_rpcstyle_single_on_new(self):
        self.multi = self.env["test_orm.multi"].new({
            "name": "What is up?",
        })
        self.multi.lines = [Command.create({'name': str(name)}) for name in range(10)]
        self.operations()

    def test_many2one_integer(self):
        """Test several models one2many with same inverse Integer field"""
        # utility function to convert records to tuples with id,name
        def t(records):
            return records.mapped(lambda r: (r.id, r.name))

        books = self.Book.search([])
        movies = self.Movie.search([])
        movies_without_edition = movies.filtered(lambda r: not r.editions)
        movies_with_edition = movies.filtered(lambda r: r.editions)
        movie_editions = movies_with_edition.editions
        one_movie_edition = movie_editions[0]

        res_movies_without_edition = self._search(self.Movie, [('editions', '=', False)])
        self.assertItemsEqual(t(res_movies_without_edition), t(movies_without_edition))

        res_movies_with_edition = self._search(self.Movie, [('editions', '!=', False)])
        self.assertItemsEqual(t(res_movies_with_edition), t(movies_with_edition))

        res_books_with_movie_edition = self._search(self.Book, [('editions', 'in', movie_editions.ids)])
        self.assertFalse(t(res_books_with_movie_edition))

        res_books_without_movie_edition = self._search(self.Book, [('editions', 'not in', movie_editions.ids)])
        self.assertItemsEqual(t(res_books_without_movie_edition), t(books))

        res_books_without_one_movie_edition = self._search(self.Book, [('editions', 'not in', movie_editions[:1].ids)])
        self.assertItemsEqual(t(res_books_without_one_movie_edition), t(books))

        res_books_with_one_movie_edition_name = self._search(self.Book, [('editions', '=', movie_editions[:1].name)])
        self.assertFalse(t(res_books_with_one_movie_edition_name))

        res_books_without_one_movie_edition_name = self._search(self.Book, [('editions', '!=', movie_editions[:1].name)])
        self.assertItemsEqual(t(res_books_without_one_movie_edition_name), t(books))

        res_movies_not_of_edition_name = self._search(self.Movie, [('editions', '!=', one_movie_edition.name)])
        self.assertItemsEqual(t(res_movies_not_of_edition_name), t(movies.filtered(lambda r: one_movie_edition not in r.editions)))

    def test_many2one_reference_callable_ondelete(self):
        """Removing lines from a one2many whose inverse is a many2one_reference
        with a callable ondelete must apply the policy returned by it."""
        # book: ondelete is 'cascade', removed editions are deleted
        book = self.Book.search([('name', '=', 'Nineteen Eighty Four')])
        first, fourth = book.editions.sorted('name')
        self.assertEqual(first.name, 'First edition')
        book.editions = [Command.unlink(first.id)]
        self.assertFalse(first.exists())
        self.assertEqual(book.editions, fourth)
        book.editions = [Command.clear()]
        self.assertFalse(fourth.exists())
        self.assertFalse(book.editions)

        # movie: ondelete is 'set null', removed editions are kept
        movie = self.Movie.search([('name', '=', 'The Gold Rush')])
        editions = movie.editions
        self.assertEqual(len(editions), 2)
        movie.editions = [Command.unlink(editions[0].id)]
        self.assertTrue(editions[0].exists())
        self.assertFalse(editions[0].res_id)
        self.assertEqual(movie.editions, editions[1])
        movie.editions = [Command.set([])]
        self.assertEqual(editions.exists(), editions)
        self.assertFalse(any(editions.mapped('res_id')))
        self.assertFalse(movie.editions)

    def test_many2one_reference_inverse_cache(self):
        """Writing on a many2one_reference updates the cache of its inverses."""
        gold_rush = self.Movie.search([('name', '=', 'The Gold Rush')])
        other = self.Movie.search([('name', '=', 'Imaginary movie')])
        edition = gold_rush.editions[0]
        self.assertEqual(len(gold_rush.editions), 2)
        self.assertFalse(other.editions)

        edition.res_id = other.id
        with self.assertQueryCount(0):
            self.assertNotIn(edition, gold_rush.editions)
            self.assertEqual(other.editions, edition)

        edition.res_id = False
        with self.assertQueryCount(0):
            self.assertFalse(other.editions)
            self.assertEqual(len(gold_rush.editions), 1)

        # check that the cache is consistent with the database
        cached = (gold_rush.editions, other.editions)
        self.env.invalidate_all()
        self.assertEqual((gold_rush.editions, other.editions), cached)

    def test_merge_partner(self):
        model = self.env['test_orm.field_with_caps']
        partner = self.env['res.partner']

        p1 = partner.create({'name': 'test1'})
        p2 = partner.create({'name': 'test2'})

        model1 = model.create({'pArTneR_321_id': p1.id})
        model2 = model.create({'pArTneR_321_id': p2.id})

        self.env['base.partner.merge.automatic.wizard']._merge((p1 + p2).ids, p1)

        self.assertFalse(p2.exists())
        self.assertTrue(p1.exists())

        self.assertEqual(model1.pArTneR_321_id, p1)
        self.assertTrue(model2.exists())
        self.assertEqual(model2.pArTneR_321_id, p1)

    def test_cache_invalidation(self):
        """ Cache invalidation for one2many with integer inverse. """
        Attachment = self.registry['test_orm.attachment']

        def modified(self, fnames, *args, **kwargs):
            if not self:
                return None
            comodel = self.env[self.res_model]
            if 'res_id' in fnames and 'attachment_ids' in comodel:
                record = comodel.browse(self.res_id)
                record.invalidate_recordset(['attachment_ids'])
                record.modified(['attachment_ids'])
            return super(Attachment, self).modified(fnames, *args, **kwargs)

        self.patch(Attachment, 'modified', modified)

        record0 = self.env['test_orm.attachment.host'].create({})
        with self.assertQueryCount(0):
            self.assertFalse(record0.attachment_ids, "inconsistent cache")

        # creating attachment must compute name and invalidate attachment_ids
        attachment = self.env['test_orm.attachment'].create({
            'res_model': record0._name,
            'res_id': record0.id,
        })
        self.env.flush_all()
        with self.assertQueryCount(0):
            self.assertEqual(attachment.name, record0.display_name,
                             "field should be computed")
        with self.assertQueryCount(1):
            self.assertEqual(record0.attachment_ids, attachment, "inconsistent cache")

        # creating a host should not attempt to recompute attachment.name
        with self.assertQueryCount(1):
            record1 = self.env['test_orm.attachment.host'].create({})
        with self.assertQueryCount(0):
            # field res_id should not have been invalidated
            attachment.res_id
        with self.assertQueryCount(0):
            self.assertFalse(record1.attachment_ids, "inconsistent cache")

        # writing on res_id must recompute name and invalidate attachment_ids
        attachment.res_id = record1.id
        self.env.flush_all()
        with self.assertQueryCount(0):
            self.assertEqual(attachment.name, record1.display_name,
                             "field should be recomputed")
        with self.assertQueryCount(1):
            self.assertEqual(record1.attachment_ids, attachment, "inconsistent cache")
        with self.assertQueryCount(1):
            self.assertFalse(record0.attachment_ids, "inconsistent cache")

    def test_recompute(self):
        """ test recomputation of fields that indirecly depend on one2many """
        discussion = self.env.ref('test_base.discussion_0')
        self.assertTrue(discussion.messages)

        # detach message from discussion
        message = discussion.messages[0]
        message.discussion = False

        # DLE P54: a computed stored field should not depend on the context
        # writing on the one2many and actually modifying the relation must
        # trigger recomputation of fields that depend on its inverse many2one
        # self.assertNotIn(message, discussion.messages)
        # discussion.with_context(compute_name='X').write({'messages': [(4, message.id)]})
        # self.assertEqual(message.name, 'X')

        # writing on the one2many without modifying the relation should not
        # trigger recomputation of fields that depend on its inverse many2one
        # self.assertIn(message, discussion.messages)
        # discussion.with_context(compute_name='Y').write({'messages': [(4, message.id)]})
        # self.assertEqual(message.name, 'X')

    def test_dont_write_the_existing_childs(self):
        """ test that the existing child should not be changed when adding a new child to the parent.
        This is the behaviour of the form view."""
        parent = self.env['test_orm.model_parent_m2o'].create({
            'name': 'parent',
            'child_ids': [Command.create({'name': 'A'})],
        })
        a = parent.child_ids[0]
        parent.write({'child_ids': [Command.link(a.id), Command.create({'name': 'B'})]})

    def test_create_with_commands(self):
        # create lines and warm up caches
        order = self.env['test_orm.order'].create({
            'line_ids': [Command.create({'product': name}) for name in ('set', 'sept')],
        })
        line1, line2 = order.line_ids

        # INSERT, UPDATE of line1
        with self.assertQueryCount(2):
            self.env['test_orm.order'].create({
                'line_ids': [Command.set(line1.ids)],
            })

        # INSERT order, INSERT thief, UPDATE of line1+line2
        with self.assertQueryCount(3):
            order = self.env['test_orm.order'].create({
                'line_ids': [Command.set(line1.ids)],
            })
            thief = self.env['test_orm.order'].create({
                'line_ids': [Command.set((line1 + line2).ids)],
            })

        # the lines have been stolen by thief
        self.assertFalse(order.line_ids)
        self.assertEqual(thief.line_ids, line1 + line2)

    def test_recomputation_ends(self):
        """ Regression test for neverending recomputation. """
        parent = self.env['test_orm.model_parent_m2o'].create({'name': 'parent'})
        child = self.env['test_orm.model_child_m2o'].create({'name': 'A', 'parent_id': parent.id})
        self.assertEqual(child.size1, 6)

        # delete parent, and check that recomputation ends
        parent.unlink()
        self.env.flush_all()

    def test_compute_stored_many2one_one2many(self):
        container = self.env['test_orm.compute.container'].create({'name': 'Foo'})
        self.assertFalse(container.member_ids)
        member = self.env['test_orm.compute.member'].create({'name': 'Foo'})
        # at this point, member.container_id must be computed for member to
        # appear in container.member_ids
        self.assertEqual(container.member_ids, member)
        self.assertEqual(container.member_count, 1)

        # Changing member.name will trigger recomputing member.container_id,
        # container.member_ids and container.member_count. Since we are setting
        # the name to bar, it will be detached from container, resulting in a
        # member_count of zero on the container.
        member.name = 'Bar'
        self.assertEqual(container.member_count, 0)

        # Reattach member to container again
        member.name = 'Foo'
        self.assertEqual(container.member_count, 1)

    def test_reward_line_delete(self):
        order = self.env['test_orm.order'].create({
            'line_ids': [
                Command.create({'product': 'a'}),
                Command.create({'product': 'b'}),
                Command.create({'product': 'b', 'reward': True}),
            ],
        })
        line0, line1, line2 = order.line_ids

        # this is what the client sends to delete the 2nd line; it should not
        # crash when deleting the 2nd line automatically deletes the 3rd line
        order.write({
            'line_ids': [
                Command.link(line0.id),
                Command.delete(line1.id),
                Command.link(line2.id),
            ],
        })
        self.assertEqual(order.line_ids, line0)

        # but linking a missing line on purpose is an error
        with self.assertRaises(MissingError):
            order.write({
                'line_ids': [Command.link(line0.id), Command.link(line1.id)],
            })

    def test_new_real_interactions(self):
        """ Test and specify the interactions between new and real records.
        Through m2o and o2m, with real/unreal records on both sides, the behavior
        varies greatly.  At least, the behavior will be clearly consistent and any
        change will have to adapt the current test.
        """
        ##############
        # REAL - NEW #
        ##############
        parent = self.env['test_orm.model_parent_m2o'].create({'name': 'parentB'})
        new_child = self.env['test_orm.model_child_m2o'].new({'name': 'B', 'parent_id': parent.id})

        # wanted behavior: when creating a new with a real parent id, the child
        # isn't present in the parent childs until true creation
        self.assertFalse(parent.child_ids)
        self.assertEqual(new_child.parent_id, parent)

        # current (wanted?) behavior: when adding a new record to a real record
        # o2m, the record is created, but not linked to the new in cache
        # REAL.O2M += NEW RECORD
        parent.child_ids += new_child
        self.assertTrue(parent.child_ids)
        self.assertNotEqual(parent.child_ids, new_child)

        #############
        # NEW - NEW #
        #############
        # wanted behavior: linking new records to new records is totally fine
        new_parent = self.env['test_orm.model_parent_m2o'].new({
            "name": 'parentC3PO',
            "child_ids": [(0, 0, {"name": "C3"})],
        })
        self.assertEqual(new_parent, new_parent.child_ids.parent_id)
        self.assertFalse(new_parent.id)
        self.assertTrue(new_parent.child_ids)
        self.assertFalse(new_parent.child_ids.ids)

        new_child = self.env['test_orm.model_child_m2o'].new({
            'name': 'PO',
        })
        new_parent.child_ids += new_child
        self.assertIn(new_child, new_parent.child_ids)
        self.assertEqual(len(new_parent.child_ids), 2)
        self.assertListEqual(new_parent.child_ids.mapped('name'), ['C3', 'PO'])

        new_child2 = self.env['test_orm.model_child_m2o'].new({
            'name': 'R2D2',
            'parent_id': new_parent.id,
        })
        self.assertIn(new_child2, new_parent.child_ids)
        self.assertEqual(len(new_parent.child_ids), 3)
        self.assertListEqual(new_parent.child_ids.mapped('name'), ['C3', 'PO', 'R2D2'])

        ###############################
        # NEW TO REAL CONVERSION TEST #
        ###############################

        # A bit out of scope, but was interesting to check everything was
        # working fine on the way.
        name = type(new_parent).name
        child_ids = type(new_parent).child_ids
        parent = self.env['test_orm.model_parent_m2o'].create({
            'name': name.convert_to_write(new_parent.name, new_parent),
            'child_ids': child_ids.convert_to_write(new_parent.child_ids, new_parent),
        })
        self.assertEqual(len(parent.child_ids), 3)
        self.assertEqual(parent, parent.child_ids.parent_id)
        self.assertEqual(parent.child_ids.mapped('name'), ['C3', 'PO', 'R2D2'])

    def test_new_real_inverse_cache(self):
        """ Assigning a real parent to a new child does not add the child to the
        cached one2many of the parent, as the child does not exist in the database.
        """
        parent = self.env['test_orm.model_parent_m2o'].create({
            'name': 'parent',
            'child_ids': [Command.create({'name': 'A'})],
        })
        child = parent.child_ids
        self.assertEqual(parent.child_ids, child)  # populate the o2m cache

        new_child = self.env['test_orm.model_child_m2o'].new({'name': 'B'})
        new_child.parent_id = parent
        self.assertEqual(new_child.parent_id, parent)
        self.assertEqual(parent.child_ids, child)

    def test_parent_id(self):
        Team = self.env['test_orm.team']
        Member = self.env['test_orm.team.member']

        team1 = Team.create({'name': 'ORM'})
        team2 = Team.create({'name': 'Bugfix', 'parent_id': team1.id})
        team3 = Team.create({'name': 'Support', 'parent_id': team2.id})

        Member.create({'name': 'Raphael', 'team_id': team1.id})
        member2 = Member.create({'name': 'Noura', 'team_id': team3.id})
        Member.create({'name': 'Ivan', 'team_id': team2.id})

        # Make sure we don't have an infinite recursion on making the following search
        Team.search([('member_ids', 'child_of', member2.id)])

        # Also, test a simple infinite loop if record is marked as a parent of itself
        team1.parent_id = team1.id
        # Check that the search is not stuck in the loop
        self._search(Team, [('id', 'parent_of', team1.id)])
        self._search(Team, [('id', 'child_of', team1.id)])

    def test_create_one2many_with_unsearchable_field(self):
        unsearchableO2M = self.env['test_orm.unsearchable.o2m']

        # Create a parent record
        parent_record1 = unsearchableO2M.create({
            'name': 'Parent 1',
        })

        # Create another parent record
        parent_record2 = unsearchableO2M.create({
            'name': 'Parent 2',
        })

        children = {parent_record1.id: [], parent_record2.id: []}
        # Create child records linked to parent_record1
        for i in range(5):
            child = unsearchableO2M.create({
                'name': f'Child {i}',
                'stored_parent_id': parent_record1.id,
                'parent_id': parent_record1.id,
            })
            self.assertEqual(child.parent_id, parent_record1)
            children[parent_record1.id].append(child.id)

        # Create child records linked to parent_record2
        for i in range(5, 10):
            child = unsearchableO2M.create({
                'name': f'Child {i}',
                'stored_parent_id': parent_record2.id,
                'parent_id': parent_record2.id,
            })
            self.assertEqual(child.parent_id, parent_record2)
            children[parent_record2.id].append(child.id)

        # invalidating the cache to force reading one2many again
        self.env.invalidate_all()
        with self.assertRaisesRegex(ValueError, r'it is not stored'):
            # Make sure the parent_record1 only has its own child records
            self.assertEqual(parent_record1.child_ids.ids, children[parent_record1.id])

    def test_computed_inverse_one2many(self):
        record = self.env['test_orm.computed_inverse_one2many'].create({
            'name': 'SuperRecord',
            'low_priority_line_ids': [Command.create({
                'name': 'SuperChild 01',
                'priority': 1,
            })],
        })
        self.assertTrue(record.low_priority_line_ids.ids)

        record.low_priority_line_ids = [Command.create({
            'name': 'SuperChild 02',
            'priority': 2,
        })]
        self.assertEqual(len(record.low_priority_line_ids.ids), 2)

    def test_commands_inactive(self):
        """
        Check the behaviour of LINK, UNLINK, and CLEAR commands for one2many fields.
        If this test is broken the optimization for _load_records (see must_update)
        may be broken.
        """
        def create_data(linked):
            parent = self.env['test_orm.model_active_field'].create({})
            child = self.env['test_orm.model_active_field'].create({'parent_id': parent.id if linked else False})
            child.active = False
            self.assertEqual(parent.children_ids.ids, [])
            self.assertEqual(parent.with_context(active_test=False).children_ids.ids, [child.id] if linked else [])
            return parent, child

        fname = 'children_ids'
        field = self.env['test_orm.model_active_field']._fields[fname]

        # Ensure that LINK command ADDS inactive records
        parent, child = create_data(True)
        # convert_to_cache with field values does not include inactive records
        self.assertEqual(field.convert_to_cache(parent[fname], parent), ())
        # we can get the inactive records explicitly
        self.assertEqual(field.convert_to_cache(parent.with_context(active_test=False)[fname], parent), (child.id,))
        commands = [Command.link(child.id)]
        # convert_to_cache with LINK command includes inactive records
        self.assertEqual(field.convert_to_cache(commands, parent), (child.id,))
        # The right way to compare them
        self.assertEqual(
            field.convert_to_cache(parent.with_context(active_test=False)[fname], parent),
            field.convert_to_cache(commands, parent),
        )
        # Running the commands and checking the result
        parent.children_ids = commands
        self.assertEqual(parent.children_ids.ids, [])
        self.assertEqual(parent.with_context(active_test=False).children_ids.ids, [child.id])

        # Ensure that UNLINK command REMOVES inactive records
        parent, child = create_data(False)
        commands = [Command.unlink(child.id)]
        # convert_to_cache with UNLINK command removes inactive records
        self.assertEqual(field.convert_to_cache(commands, parent), ())
        # The right way to compare them
        self.assertEqual(
            field.convert_to_cache(parent.with_context(active_test=False)[fname], parent),
            field.convert_to_cache(commands, parent),
        )
        # Running the commands and checking the result
        parent.children_ids = commands
        self.assertEqual(parent.children_ids.ids, [])
        self.assertEqual(parent.with_context(active_test=False).children_ids.ids, [])

        # Ensure that CLEAR command DOES NOT REMOVE inactive records
        parent, child = create_data(True)
        commands = [Command.clear()]
        # convert_to_cache with CLEAR command is empty
        self.assertEqual(field.convert_to_cache(commands, parent), ())
        # convert_to_cache with field values does not include inactive records
        self.assertEqual(field.convert_to_cache(parent[fname], parent), ())
        # The right way to compare them
        self.assertEqual(
            field.convert_to_cache(parent[fname], parent),
            field.convert_to_cache(commands, parent),
        )
        # Running the commands and checking the result
        parent.children_ids = commands
        self.assertEqual(parent.children_ids.ids, [])
        self.assertEqual(parent.with_context(active_test=False).children_ids.ids, [child.id])
