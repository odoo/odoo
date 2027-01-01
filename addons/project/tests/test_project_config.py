from .test_project_base import TestProjectCommon


class TestProjectConfig(TestProjectCommon):
    """Test module configuration and its effects on projects."""

    @classmethod
    def setUpClass(cls):
        super(TestProjectConfig, cls).setUpClass()
        cls.Settings = cls.env["res.config.settings"]
        cls.user_settings_project_manager = cls.env['res.users.settings']._find_or_create_for_user(cls.user_projectmanager)
        cls.user_settings_project_user = cls.env['res.users.settings']._find_or_create_for_user(cls.user_projectuser)

    def test_project_stages_feature_enable_views(self):
        """Check that the Gantt, Calendar and Activities views are
        enabled when the 'Project Stage' feature is enabled.
        """
        self.Settings.create({"group_project_stages": True}).execute() # enabling feature
        menu_ids = set([self.env.ref('project.menu_projects').id, self.env.ref('project.menu_projects_config').id])
        menu_loaded = set(self.env['ir.ui.menu']._load_menus_blacklist())
        self.assertTrue(menu_ids.issubset(menu_loaded), "The menu project and menu projects config should be loaded")

    def test_copy_project_manager_embedded_config_as_default(self):
        """
        Test that when a user gets the embedded actions configs of a projet, he gets the configs of
        the project manager as default if he has no personal configuration yet for a particular action.
        The configs he gets should also be copied in its user's settings.
        """
        project = self.env['project.project'].create({
            'name': 'Test Project',
            'user_id': self.user_projectmanager.id,
        })
        project_action = self.env['ir.actions.act_window'].create({
            'name': 'Test Project Action',
            'res_model': 'project.project',
        })
        # Create the embedded action config for the project manager
        project_manager_config = self.env['res.users.settings.embedded.action'].create({
            'user_setting_id': self.user_settings_project_manager.id,
            'action_id': project_action.id,
            'res_model': 'project.project',
            'res_id': project.id,
            'embedded_actions_order': 'false,3,2,1',
            'embedded_actions_visibility': '1,2,3',
            'embedded_visibility': True,
        })

        # The project user has no personal configuration yet
        self.assertFalse(self.user_settings_project_user.embedded_actions_config_ids)
        # He should get the project manager configuration as default
        project_user_config = self.user_settings_project_user.with_context(
            res_model='project.project',
            res_id=project.id,
        ).get_embedded_actions_settings()
        self.assertDictEqual(
            project_user_config[f'{project_action.id}+{project.id}'],
            {
                'embedded_actions_order': [False, 3, 2, 1],
                'embedded_actions_visibility': [1, 2, 3],
                'embedded_visibility': True,
            },
        )

        # Check that the config has indeed been copied for the project user
        project_user_config = self.user_settings_project_user.embedded_actions_config_ids
        self.assertEqual(len(project_user_config), 1, 'There should be one embedded action setting created.')
        self.assertEqual(project_user_config.action_id, project_manager_config.action_id, 'The action should match the one set in the project manager config.')
        self.assertEqual(project_user_config.res_id, project_manager_config.res_id, 'The res_id should match the one set in the project manager config.')
        self.assertEqual(project_user_config.res_model, project_manager_config.res_model, 'The res_model should match the one set in the project manager config.')
        self.assertEqual(project_user_config.embedded_actions_order, project_manager_config.embedded_actions_order, 'The embedded actions order should match the one set in the project manager config.')
        self.assertEqual(project_user_config.embedded_actions_visibility, project_manager_config.embedded_actions_visibility, 'The embedded actions visibility should match the one set in the project manager config.')
        self.assertEqual(project_user_config.embedded_visibility, project_manager_config.embedded_visibility, 'The embedded visibility should match the one set in the project manager config.')

    def test_no_copy_project_manager_embedded_config_as_default(self):
        """
        Test that when a user gets the embedded actions configs of a projet, he does not get the configs of
        the project manager as default if he already has a personal configuration for some actions.
        """
        project = self.env['project.project'].create({
            'name': 'Test Project',
            'user_id': self.user_projectmanager.id,
        })
        project_action = self.env['ir.actions.act_window'].create({
            'name': 'Test Project Action',
            'res_model': 'project.project',
        })
        # Create the embedded action config for the project manager
        self.env['res.users.settings.embedded.action'].create({
            'user_setting_id': self.user_settings_project_manager.id,
            'action_id': project_action.id,
            'res_model': 'project.project',
            'res_id': project.id,
            'embedded_actions_order': 'false,3,2,1',
            'embedded_actions_visibility': '1,2,3',
            'embedded_visibility': True,
        })
        # The project user already has a personal configuration
        user_config = self.env['res.users.settings.embedded.action'].create({
            'user_setting_id': self.user_settings_project_user.id,
            'action_id': project_action.id,
            'res_model': 'project.project',
            'res_id': project.id,
            'embedded_actions_order': 'false,1,2,3',
            'embedded_actions_visibility': '2,3',
            'embedded_visibility': False,
        })
        self.assertEqual(len(self.user_settings_project_user.embedded_actions_config_ids), 1)

        # He should get his personal configuration as default
        project_user_config = self.user_settings_project_user.with_context(
            res_model='project.project',
            res_id=project.id,
        ).get_embedded_actions_settings()
        self.assertDictEqual(
            project_user_config[f'{project_action.id}+{project.id}'],
            {
                'embedded_actions_order': [False, 1, 2, 3],
                'embedded_actions_visibility': [2, 3],
                'embedded_visibility': False,
            },
        )

        # Check that no new config has been created for the project user
        project_user_config = self.user_settings_project_user.embedded_actions_config_ids
        self.assertEqual(len(project_user_config), 1, 'There should still be only one embedded action setting created.')
        self.assertEqual(project_user_config, user_config, 'The existing user config should be unchanged.')

    def _get_project_menu(self, settings, project, action):
        return settings.with_user(settings.user_id).with_context(
            parent_action_id=action.id, res_model='project.project', res_id=project.id,
        ).get_embedded_actions_settings()

    def test_project_default_embedded_config(self):
        tasks = self.env.ref('project.act_project_project_2_project_task_all')
        updates = self.env.ref('project.project_update_all_action')
        expected = {
            'embedded_actions_visibility': [False, self.env.ref('project.project_embedded_action_project_overview').id],
            'embedded_actions_order': [],
            'embedded_visibility': True,
        }
        for user_settings, manager_id in (
            (self.user_settings_project_manager, self.user_projectmanager.id),
            (self.user_settings_project_user, self.user_projectmanager.id),
            (self.user_settings_project_user, False),
        ):
            with self.subTest(user=user_settings.user_id.name, manager_id=manager_id):
                project = self.env['project.project'].create({
                    'name': 'Project without a top menu configuration',
                    'user_id': manager_id,
                    'privacy_visibility': 'employees',
                })
                key = f'{tasks.id}+{project.id}'
                # Opening the menu of the updates should not enable the one of the tasks.
                self.assertNotIn(key, self._get_project_menu(user_settings, project, updates))
                self.assertEqual(self._get_project_menu(user_settings, project, tasks)[key], expected)
                self.assertEqual(user_settings.get_embedded_actions_settings()[key], expected)

                user_settings.set_embedded_actions_setting(tasks.id, project.id, {'embedded_actions_visibility': [False]})
                self.assertEqual(self._get_project_menu(user_settings, project, tasks)[key]['embedded_actions_visibility'], [False])

    def test_project_user_can_access_top_menu_actions(self):
        for xml_id in (
            'project.project_embedded_action_project_overview',
            'project.project_embedded_action_project_burndown_chart',
            'project.project_embedded_action_update_burndown_chart',
        ):
            with self.subTest(xml_id=xml_id):
                action = self.env.ref(xml_id).with_user(self.user_projectuser).with_context(active_id=self.project_pigs.id)
                self.assertTrue(action.is_visible)

    def test_updates_and_reports_hidden_on_project_template(self):
        self.project_pigs.is_template = True
        for xml_id in (
            'project.project_embedded_action_project_updates',
            'project.project_embedded_action_project_burndown_chart',
            'project.project_embedded_action_update_burndown_chart',
            'project.project_embedded_action_time_by_stage',
        ):
            with self.subTest(xml_id=xml_id):
                action = self.env.ref(xml_id).with_user(self.user_projectmanager).with_context(active_id=self.project_pigs.id)
                self.assertFalse(action.is_visible)
