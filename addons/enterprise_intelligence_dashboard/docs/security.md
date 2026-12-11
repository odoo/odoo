# Security and governance

EID groups control access to the EID dashboards and intentionally imply native business roles. These are privileged manager/read-accounting roles, not a new universal read-only role. Native business-model ACLs, record rules and protected fields remain authoritative for each live source. Hiding a cell, tab or figure is not a security boundary.

| EID role | Intended scope | Native role implied by this addon |
|---|---|---|
| Executive | Cross-domain current-company overview | All four EID roles below, including their native privileges |
| Finance | Collections, receivables and accounting analysis | `account.group_account_readonly` |
| Sales | Confirmed-order/quotation sales analysis | `sales_team.group_sale_manager` |
| Inventory | Inventory and warehouse operations, including cost | `stock.group_stock_manager` |
| Procurement | Procurement and replenishment | `purchase.group_purchase_manager` |

The final `group_ids` configuration, `ROLE_BY_KEY` server mapping and security XML are the implementation authority. The required-group metadata does not override the server's mapping. Do not give an EID Inventory/Procurement/Sales role to someone who must not receive the corresponding native manager privileges. Separate restricted reader roles remain a future policy extension.

## Server boundary

- `_eid_check_access` rejects EID readonly serialization for users outside the configured required role.
- `_get_serialized_readonly_dashboard` scopes EID source domains and source context to `env.company`. It resolves date markers at read time.
- The extension only changes dashboards marked with an EID key; foreign/core dashboards remain unchanged.
- No reporting `sudo()` is used to bypass business source rules.
- EID templates are code-owned and serialized from reviewed files. The custom action disables edit/builder controls; editing a stored EID snapshot is not the supported customization path.
- Governance keys survive native duplication. Only system administrators can change them through ORM writes; dashboard-manager rights alone do not permit removing the EID role boundary.

Warehouse-specific and branch-specific restrictions must be implemented as native record rules/data access, then tested with actual users. The baseline does not invent company-specific warehouse ACLs. Audit requirements and field confidentiality beyond the native restrictions need a separate reviewed policy.

## Exports and shares

Use Odoo's existing export permission policy. Spreadsheet exports and downloaded files can contain sensitive snapshots; access revocation does not delete prior downloads. A read-only view is not export prevention.

The addon blocks creation and reassignment of native public snapshot shares for EID dashboards. Public serving also rejects legacy EID-linked shares independently of a valid token. Foreign/core dashboard shares retain native behavior. This application is intended for signed-in users inside Odoo. Exports still require review under native policy; do not assume a hidden share button alone is security.

## Mandatory staging checks

Test with at least an executive, finance user, salesperson, stock user without cost access, stock manager, purchaser and an unauthorized internal user. Repeat with two companies using different currencies and a user allowed in both. Confirm source record drill-through and exports have the same authorization as the dashboard. Record denied behavior and verify no sample fallback or cached financial result appears.
