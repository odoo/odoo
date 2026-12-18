# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Project Mail Plugin',
    'category': 'Services/Project',
    'sequence': 5,
    'summary': 'Transform emails received in your mailbox into tasks',
    'description': """
Lets the mail plugin search projects and tasks, create a task from an email and log the email on a task.
    """,
    'website': 'https://www.odoo.com/app/project',
    'depends': [
        'project',
        'mail_plugin',
    ],
    'auto_install': True,
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
