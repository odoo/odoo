# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    'name': 'Purchase Agreements',
    'version': '0.1',
    'category': 'Supply Chain/Purchase',
    'description': """
This module allows you to manage your Purchase Agreements.
===========================================================

Manage calls for tenders and blanket orders. Calls for tenders are used to get
competing offers from different vendors and select the best ones. Blanket orders
are agreements you have with vendors to benefit from a predetermined pricing.
""",
    'depends': ['purchase'],
    'demo': ['data/purchase_requisition_demo.xml'],
    'data': [
        'data/purchase_requisition_data.xml',
        'views/product_views.xml',
        'views/purchase_views.xml',
        'views/purchase_requisition_views.xml',
        'report/purchase_requisition_report.xml',
        'report/report_purchaserequisition.xml',
        'security/ir.access.csv',
    ],
    'assets': {
        'web.assets_backend': [
            'purchase_requisition/static/src/warning_widget.js',
            'purchase_requisition/static/src/warning_widget.xml',
            'purchase_requisition/static/src/purchase_order_line.js',
            'purchase_requisition/static/src/purchase_order_line.xml',
        ],
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
