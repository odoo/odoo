# MG-MMS Voyage Estimation — MG-SP04

Versioned commercial studies extend the native MG-MMS approval foundation.
Each estimate references one fixture and a vessel covered by that fixture.
Original estimates, revised forecasts and scenarios remain distinct records.
No estimate or scenario posts accounting entries.

## Assumptions and calculation

- Laden/ballast sea days = distance in nautical miles / speed in knots / 24.
- Port days = loading + discharging + waiting + other port days.
- Bunker tonnes = laden sea days × laden consumption + ballast sea days ×
  ballast consumption + port days × port consumption.
- Revenue = revenue assumptions; voyage expenses = bunker cost + voyage-cost
  assumptions; total expenses = voyage expenses + operating-cost assumptions.
- Contribution = revenue − voyage expenses; estimated operating result =
  revenue − total expenses.
- Break-even freight = (total expenses − nonfreight revenue) / cargo tonnes.
- Unit costs divide total expenses by cargo tonnes or nautical miles. Margin
  divides estimated operating result by revenue.

Undefined denominators are shown as **Not computable**. Quantities, speeds,
prices and resulting calculations must remain finite and nonnegative where
applicable. Positive distance requires positive speed. Assumption lines support
fixed quantities, cargo tonnes, total days and nautical miles, with an explicit
multiplier. Foreign amounts use a captured standard Odoo exchange rate dated at
the estimate date; missing required rates fail rather than assume 1:1.

## Explicit TCE methodology

Configure a company policy selecting total or sea days, deductible cost
categories and whether bunker cost is included. TCE = (revenue − selected costs
− included bunkers) / selected days. The policy must be active and effective at
approval. Its formula becomes immutable after its first completed independent
approval. Archive it and create another policy for changed terms. TCE is a
commercial contribution measure, not accounting net profit. No financial
methodology or authorization threshold is seeded as effective company policy.

## Version workflow

Submit an original estimate for independent approval. Approved studies cannot
be reset into editable drafts. The forecast/scenario wizard creates a new draft
with its original and predecessor lineage, reason and sequential revision.
A forecast requires an approved original. Scenarios may start from draft or
approved studies. Fuel price, duration, distance, cargo and freight factors
change copied assumptions while preserving the original study. Each new
version has its own approval lifecycle.

## Accounting actuals

An optional standard analytic account identifies accessible posted analytic
items linked to posted journal entries. Income and expense account types are
summarized in company currency, including reversal signs. Read access is checked
under the original user; the module does not grant accounting permissions.
The native drilldown exposes the accessible source items. This is an analytic
scope result; it is not a claim that full voyage financial closing is complete.
No configured scope, denied accounting access and no accessible posted data
have distinct states and do not masquerade as zero actual profit.

## Security, interface and limits

Company, fixture and vessel permissions apply to studies, child assumptions,
revision wizards, approval evidence and attachments. Submitted binary evidence
is immutable. Native Kanban, forms, lists, search, count graph/pivot and Vessel
360 smart buttons use actual records. Responsive scoped styling and Arabic
translations support RTL and English LTR.

The full voyage forecast allocation, recognized-revenue policy, financial
closing wizard, optional Enterprise apps and provider data feeds remain future
requirements. Community tests do not establish Enterprise/Odoo.sh acceptance.
See project evidence and the requirement register for current verification and
UAT status.
