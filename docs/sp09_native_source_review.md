# MG-SP09 native source review and implementation entry

Status: In Progress (source preflight only; bunker functionality Not Implemented).

Reviewed actual Odoo19 source at commit
460f5c1ab6addf93b3e9e8c48487ec983a4c8b10, before any M12 model is added.

| Native source | Confirmed integration boundary |
|---|---|
| addons/stock_account/models/stock_move.py | Move value, incoming/outgoing valuation, remaining quantity/value, native account_move_id and analytic hooks. _action_done calls native _set_value and _create_account_move. Do not create a custom valuation layer/ledger. |
| addons/stock_account/models/stock_location.py | valuation_account_id and native internal/transit ownership valuation. Posting depends on the actual product/location/company setup. |
| addons/stock_account/models/product.py | Native cost methods, valuation, stock valuation/variation accounts, company settings and FIFO/AVCO methods. |
| addons/purchase_stock/models/stock_move.py | purchase_line_id, quotation/bill value sources and related invoice discovery. Reuse Purchase/Inventory rather than parallel purchases. |
| addons/stock_account/models/account_move.py | Native stock_move_ids and bill posting/revaluation hooks. A purchase and a physical consumption are not two independent sources of accounting expense. |
| addons/uom/models/uom_uom.py | _compute_quantity performs factor conversion without enforcing physical dimensional compatibility; _has_common_reference must be checked explicitly. Odoo19 uses relative_uom_id and factor. Do not invent legacy category fields. |
| addons/uom/data/uom_data.xml | Native kg and Ton XML IDs are uom.product_uom_kgm and uom.product_uom_ton. Mass/volume conversion needs explicit density/conditions and must never be inferred. |
| custom_addons/mg_vessel/models/vessel.py | Retained vessel stock_location_id, company and analytic_account_id. |
| custom_addons/mg_voyage_control/models/reports.py | Filed report fuel and ROB values are operational observations, not valued stock balances. Filed facts/corrections and UUID receipt are immutable. |

## Planned vertical slice, not completed functionality

Use native products and stock locations for vessel tanks; no duplicate product,
currency, supplier, warehouse or financial balance models. Capture legally
owned/consigned stock ownership explicitly. Customer cargo is never fuel stock.

Define dated configurable operating and financial policy, tank/product/unit/
capacity and source responsibility. No accounts, ships, fuel prices, authority
limits, density, consumption expectations or statutory requirements are seeded.

Preserve the physical identity:
opening + receipts + transfer-in - consumption - transfer-out
+ approved signed adjustments = closing. Use native quantities as the book
source; keep reported observations separate and explain their variances.

Critical acceptance cases before marking M12 Verified:

- company and all-vessel scope on operations, native stock and evidence;
- reject incompatible mass/volume units, NaN, negative values and missing density;
- one receipt/source identity, native partial receipt/backorder support;
- tank capacity and nonnegative availability across standard app/API/import paths;
- conserved tank transfers, independent adjustment authority and immutable facts;
- physical PostgreSQL races for capacity, stock availability and source reuse;
- filed daily-report observations linked once, with append-only corrections;
- actual native stock/purchase/accounting integration under configured company
  policy, with no second expense entry from MG;
- performance figures distinguish physical observations, forecasts, native
  inventory value and actual recognized GL/analytic cost.

MG-SP08 claim gates remain the active release work. This document does not mark
MG-SP09 implemented or accepted, and makes no accounting policy selection for
Majestic Global.

