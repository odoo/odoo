# -*- coding: utf-8 -*-

from odoo.fields import Command, Datetime
from odoo.exceptions import ValidationError
from odoo.tests import Form, tagged

from odoo.addons.project.tests.test_project_base import TestProjectCommon

from datetime import date


@tagged('-at_install', 'post_install')
class TestTaskDependencies(TestProjectCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids |= cls.env.ref('project.group_project_task_dependencies')
        cls.project_pigs.write({
            'allow_task_dependencies': True,
        })
        cls.task_3 = cls.env['project.task'].with_context({'mail_create_nolog': True}).create({
            'name': 'Pigs UserTask 2',
            'user_ids': cls.user_projectuser,
            'project_id': cls.project_pigs.id,
        })

    def flush_tracking(self):
        """ Force the creation of tracking values. """
        self.env.flush_all()
        self.cr.precommit.run()

    def test_task_dependencies(self):
        """ Test the task dependencies feature

            Test Case:
            =========
            1) Add task2 as dependency in task1
            2) Checks if the task1 has the task in depend_on_ids field.
        """
        self.assertEqual(len(self.task_1.depend_on_ids), 0, "The task 1 should not have any dependency.")
        self.task_1.write({
            'depend_on_ids': [Command.link(self.task_2.id)],
        })
        self.assertEqual(len(self.task_1.depend_on_ids), 1, "The task 1 should have a dependency.")
        self.task_1.write({
            'depend_on_ids': [Command.link(self.task_3.id)],
        })
        self.assertEqual(len(self.task_1.depend_on_ids), 2, "The task 1 should have two dependencies.")

    def test_cyclic_dependencies(self):
        """ Test the cyclic dependencies

            Test Case:
            =========
            1) Check initial setting on three tasks
            2) Add task2 as dependency in task1
            3) Add task3 as dependency in task2
            4) Add task1 as dependency in task3 and check a validation error is raised
            5) Add task1 as dependency in task2 and check a validation error is raised
        """
        # 1) Check initial setting on three tasks
        self.assertTrue(
            len(self.task_1.depend_on_ids) == len(self.task_2.depend_on_ids) == len(self.task_3.depend_on_ids) == 0,
            "The three tasks should depend on no tasks.")
        self.assertTrue(self.task_1.allow_task_dependencies, 'The task dependencies feature should be enable.')
        self.assertTrue(self.task_2.allow_task_dependencies, 'The task dependencies feature should be enable.')
        self.assertTrue(self.task_3.allow_task_dependencies, 'The task dependencies feature should be enable.')

        # 2) Add task2 as dependency in task1
        self.task_1.write({
            'depend_on_ids': [Command.link(self.task_2.id)],
        })
        self.assertEqual(len(self.task_1.depend_on_ids), 1, 'The task 1 should have one dependency.')

        # 3) Add task3 as dependency in task2
        self.task_2.write({
            'depend_on_ids': [Command.link(self.task_3.id)],
        })
        self.assertEqual(len(self.task_2.depend_on_ids), 1, "The task 2 should have one dependency.")

        # 4) Add task1 as dependency in task3 and check a validation error is raised
        with self.assertRaises(ValidationError):
            self.task_3.write({
                'depend_on_ids': [Command.link(self.task_1.id)],
            })
        self.assertEqual(len(self.task_3.depend_on_ids), 0, "The dependency should not be added in the task 3 because of a cyclic dependency.")

        # 5) Add task1 as dependency in task2 and check a validation error is raised
        with self.assertRaises(ValidationError):
            self.task_2.write({
                'depend_on_ids': [Command.link(self.task_1.id)],
            })
        self.assertEqual(len(self.task_2.depend_on_ids), 1, "The number of dependencies should no change in the task 2 because of a cyclic dependency.")

    def test_task_dependencies_settings_change(self):
        # set group_project_task_dependencies(True)
        self.project_chickens = self.env['project.project'].create({
            'name': 'My Chicken Project'
        })
        self.assertFalse(self.project_chickens.allow_task_dependencies, "New Projects allow_task_dependencies should default to False")

        # set group_project_task_dependencies(False)
        self.env.user.group_ids -= self.env.ref('project.group_project_task_dependencies')
        self.project_ducks = self.env['project.project'].create({
            'name': 'My Ducks Project'
        })
        self.assertFalse(self.project_ducks.allow_task_dependencies, "New Projects allow_task_dependencies should still default to False")

    def test_duplicate_project_with_task_dependencies(self):
        self.project_pigs.allow_task_dependencies = True
        self.task_1.depend_on_ids = self.task_2
        self.task_1.date_deadline = Datetime.now()
        pigs_copy = self.project_pigs.copy()

        task1_copy = pigs_copy.task_ids.filtered(lambda t: t.name == 'Pigs UserTask')
        task2_copy = pigs_copy.task_ids.filtered(lambda t: t.name == 'Pigs ManagerTask')

        self.assertEqual(len(task1_copy), 1, "Should only contain 1 copy of UserTask")
        self.assertEqual(len(task2_copy), 1, "Should only contain 1 copy of ManagerTask")

        self.assertEqual(task1_copy.depend_on_ids.ids, [task2_copy.id],
                         "Copy should only create a relation between both copy if they are both part of the project")

        task1_copy.depend_on_ids = self.task_1

        pigs_copy_copy = pigs_copy.copy()
        task1_copy_copy = pigs_copy_copy.task_ids.filtered(lambda t: t.name == 'Pigs UserTask')

        self.assertEqual(task1_copy_copy.depend_on_ids.ids, [self.task_1.id],
                         "Copy should not alter the relation if the other task is in a different project")

        self.project_pigs.allow_task_dependencies = False
        project_pigs_no_dep = self.project_pigs.copy()
        self.assertFalse(project_pigs_no_dep.allow_task_dependencies, 'The copied project should have the dependencies feature disabled')
        self.assertFalse(project_pigs_no_dep.task_ids.depend_on_ids, 'The copied task should not have any dependencies')
        self.assertFalse(project_pigs_no_dep.task_ids.dependent_ids, 'The copied task should not have any dependencies')

    def test_duplicate_project_with_subtask_dependencies(self):
        self.project_goats.allow_task_dependencies = True
        parent_task = self.env['project.task'].with_context({'mail_create_nolog': True}).create({
            'name': 'Parent Task',
            'project_id': self.project_goats.id,
            'child_ids': [
                Command.create({'name': 'Node 1', 'project_id': self.project_goats.id}),
                Command.create({'name': 'SuperNode 2', 'project_id': self.project_goats.id, 'child_ids': [Command.create({'name': 'Node 2', 'project_id': self.project_goats.id})]}),
                Command.create({'name': 'Node 3', 'project_id': self.project_goats.id}),
            ],
        })

        node1 = parent_task.child_ids[0]
        node2 = parent_task.child_ids[1].child_ids
        node3 = parent_task.child_ids[2]

        node1.dependent_ids = node2
        node2.dependent_ids = node3

        # Test copying the whole Node tree
        parent_task_copy = parent_task.copy()
        copied_children = parent_task_copy.child_ids.sorted('id')
        parent_copy_node1 = copied_children[0]
        parent_copy_node2 = copied_children[1].child_ids
        parent_copy_node3 = copied_children[2]

        # Relation should only be copied between the newly created node
        self.assertEqual(len(parent_copy_node1.dependent_ids), 1)
        self.assertEqual(parent_copy_node1.dependent_ids.ids, parent_copy_node2.ids, 'Node1copy - Node2copy relation should be present')
        self.assertEqual(len(parent_copy_node2.dependent_ids), 1)
        self.assertEqual(parent_copy_node2.dependent_ids.ids, parent_copy_node3.ids, 'Node2copy - Node3copy relation should be present')

        # Original Node should not have new relation
        self.assertEqual(len(node1.dependent_ids), 1)
        self.assertEqual(node1.dependent_ids.ids, node2.ids, 'Only Node1 - Node2 relation should be present')
        self.assertEqual(len(node2.dependent_ids), 1)
        self.assertEqual(node2.dependent_ids.ids, node3.ids, 'Only Node2 - Node3 relation should be present')

        # Test copying Node inside the chain
        single_copy_node2 = node2.copy()

        # Relation should be present between the other original node and the newly copied node
        self.assertEqual(len(single_copy_node2.depend_on_ids), 1)
        self.assertEqual(single_copy_node2.depend_on_ids.ids, node1.ids, 'Node1 - Node2copy relation should be present')
        self.assertEqual(len(single_copy_node2.dependent_ids), 1)
        self.assertEqual(single_copy_node2.dependent_ids.ids, node3.ids, 'Node2copy - Node3 relation should be present')

        # Original Node should have new relations
        self.assertEqual(len(node1.dependent_ids), 2)
        self.assertEqual(len(node3.depend_on_ids), 2)

    def test_create_from_template_keeps_subtask_dependencies(self):
        """ Test that a task created from a template keeps the dependencies its sub-tasks have in the template. """
        template = self.env['project.task'].create({
            'name': 'Template',
            'project_id': self.project_pigs.id,
            'is_template': True,
            'child_ids': [
                Command.create({'name': name, 'project_id': self.project_pigs.id, 'is_template': True})
                for name in ('Design', 'Build', 'Deliver')
            ],
        })
        subtasks = {subtask.name: subtask for subtask in template.child_ids}
        subtasks['Build'].depend_on_ids = subtasks['Design']
        subtasks['Deliver'].depend_on_ids = subtasks['Build']

        task = self.env['project.task'].browse(
            template.with_context(default_project_id=self.project_pigs.id).action_create_from_template()
        )
        copies = {subtask.name: subtask for subtask in task.child_ids}

        self.assertFalse(copies['Design'].depend_on_ids)
        self.assertEqual(copies['Build'].depend_on_ids, copies['Design'])
        self.assertEqual(copies['Deliver'].depend_on_ids, copies['Build'])

    def test_create_from_template_form_keeps_subtask_dependencies(self):
        """ Test that a task created from the form opened with a template depends on the
            sub-tasks created with it, not on the sub-tasks of the template. """
        template = self.env['project.task'].create({
            'name': 'Template',
            'project_id': self.project_pigs.id,
            'is_template': True,
            'child_ids': [
                Command.create({'name': name, 'project_id': self.project_pigs.id, 'is_template': True})
                for name in ('Design', 'Build')
            ],
        })
        subtasks = {subtask.name: subtask for subtask in template.child_ids}
        subtasks['Build'].depend_on_ids = subtasks['Design'] | self.task_1

        task = Form(self.env['project.task'].with_context(
            default_project_id=self.project_pigs.id,
            default_task_template_id=template.id,
        )).save()
        copies = {subtask.name: subtask for subtask in task.child_ids}

        self.assertEqual(copies['Build'].depend_on_ids, copies['Design'] | self.task_1,
            "The dependency inside the template should link to the new sub-task, the other one should be kept.")
        self.assertEqual(copies['Build'].state, '04_waiting_normal')
        copies['Design'].state = '1_done'
        self.task_1.state = '1_done'
        self.assertEqual(copies['Build'].state, '01_in_progress')

    def test_admin_dependency_toggle(self):
        """ Test that a Project Manager can toggle task dependencies without raising
            an AccessError on global message subtypes. Additionally, ensure that
            toggling this feature does not incorrectly strip the global dependency
            group when a project that is hidden from the user is still utilizing it.
        """
        self.env['project.project'].search([]).write({'allow_task_dependencies': False})
        self.assertFalse(self.user_projectmanager.has_group('project.group_project_task_dependencies'))
        self.project_pigs.with_user(self.user_projectmanager).write({'allow_task_dependencies': True})
        self.assertTrue(self.user_projectmanager.has_group('project.group_project_task_dependencies'))
        self.project_pigs.with_user(self.user_projectmanager).write({'allow_task_dependencies': False})
        self.assertFalse(self.user_projectmanager.has_group('project.group_project_task_dependencies'))
