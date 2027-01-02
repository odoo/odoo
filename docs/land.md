# Land transport implementation

`mg_land_transport` is a native operational TMS slice. It extends `fleet.vehicle`,
uses standard partners/employees and Odoo accounting evidence, and does not
introduce a second vehicle register or financial ledger.

Implemented:

- Company-owned trucks and trailers with payload, volume, permit validity,
  readiness and analytic account; reuse of Fleet VIN, plate, driver history,
  contracts, odometers and service logs.
- Driver partner profiles with optional HR employee links, license categories,
  expiry and availability. Employee links retain HR field restrictions.
- Configurable routes and required license categories.
- Transport orders with shared independent approval policies, protected cargo
  lines and material terms. A current approval is required at dispatch/start.
- Draft/assigned/in-progress/delivered/financially-closed trip workflow,
  cancellation before departure, ordered loading/delivery/border/rest stops.
- Many order lines per trip and split order lines over multiple trips. A lock
  and revision write serialize cargo allocation and asset/driver reservations.
  Odoo's `lock_for_update()` fails cleanly when a resource is already locked;
  stale repeatable-read transactions must retry through the Odoo transaction
  boundary. No routing optimizer is claimed.
- Server-side truck, trailer and driver overlap guards, capacity checks,
  mandatory readiness/permits and driver qualifications. Starting a trip also
  rejects resources still operating an earlier trip after its planned end.
- Immutable partial proof of delivery linked to trip, cargo allocation, order,
  shipment and customer. Quantities cannot exceed the allocation. Damage is
  recorded within delivered quantity. Every unit needs POD before delivered.
- Arrival/delivery does not close finances. Manager-only financial closure
  requires posted settlement evidence and posted customer invoices. The
  accounting bridge validates the operational metadata. No automatic invoice,
  bank execution, payroll or settlement posting is performed here.
- Company record rules, roles for dispatchers/managers, standard views and
  dispatch search filters, chatter and audit entries for trip state changes.

Configuration before use:

1. Grant Transport Dispatcher / Transport Manager roles as appropriate.
2. Configure locations, routes, required license categories and drivers.
3. Configure positive truck/trailer weight and volume capacities, explicit ready
   status and permit expiry dates. Unverified is the safe default.
4. Configure independent approval policies for `mg.transport.order` in the
   company's functional currency. No authorization amounts are preloaded.
5. Create and approve an order, allocate cargo and stops, assign, start, record
   partial/full POD, then confirm delivered. Complete accounting review and
   evidence before financial closure.

Deferred scope (not implemented by this addon):

- Contracted-carrier dispatch, regulatory working/rest-hour policies, driver
  advances/allowances, financial settlement calculation and emergency reopening.
- Automated maintenance scheduling, tires lifecycle, fuel cards, consumption
  analysis, service budgets and kilometre costing; standard Fleet remains
  available but these specialist workflows are not claimed.
- GPS/telematics, live geolocation, offline driver portal, signature capture,
  incident handling, returns/refusal/discrepancy resolution and attachment
  collection interfaces beyond standard chatter attachments.
- Load compatibility/hazard restrictions, stop-level quantities and time windows,
  route recommendation algorithms, distance computation and auto optimization.
- A dedicated customer billing workflow and automated matching of invoice value
  or quantities to transport orders. Financial evidence remains an explicit
  accounting review responsibility.

Tests cover workflow/partial POD, missing financial evidence, state/context/API
bypass attempts, protected child lines, cargo over-allocation, resource overlap,
capacity, qualification availability and cross-company asset rejection. These
are transactional tests; a two-connection concurrency stress test remains a
separate acceptance requirement before production rollout.
