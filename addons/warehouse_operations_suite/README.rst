Warehouse Operations
====================

A visible Odoo 19 application that installs the warehouse tools and provides
one application menu for inventory adjustments, location transfers, demand
estimates and warehouse configuration. It reuses the existing models, actions
and access rules of its dependencies.

Installation
------------

Deploy this module and its dependencies as server addons or through Git on
Odoo.sh. Update the application list, then install ``Warehouse Operations``
(technical name ``warehouse_operations_suite``). The standard Apps filter will
show this application because it has ``application=True``.

Uploading Python addons through Apps / Import Module does not install their
server code. The Odoo.sh project ZIP is for Git deployment, not that importer.

An optional data-only launcher ZIP, ``warehouse_operations_suite-import.zip``,
can be imported through Apps once the dependency addons are present on the
server. It contains only the manifest, menus, icon and translations. Odoo then
installs the native dependencies and creates the visible application menu.

Usage
-----

Open the Warehouse Operations application. Inventory users can access inventory
adjustments, transfers and demand estimates. Warehouse managers also see the
configuration and vertical lift task menus. Existing access rules still apply.

The application icon is reused from stock_inventory, maintained by the OCA.
