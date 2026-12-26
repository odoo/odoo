# 16 — Maritime UX and visual design system

Product: **MAJESTIC GLOBAL — MG-MMS 19**. Scope of this release: MG-SP00 and
MG-SP01. The native OWL foundation workspace is implemented in
`mg_maritime_dashboard`; full eight-domain dashboards belong to MG-SP18.
No production data, fictional KPI values or inactive future navigation are used.

## Design tokens

| Token | Value | Purpose |
|---|---|---|
| Maritime navy | `#102A43` | Identity, headings and primary information |
| Atlantic blue | `#1565A8` | Links, operational drilldowns and actions |
| Ocean teal | `#087E95` | Available-state emphasis and selection focus |
| Aqua cyan | `#21B8D5` | Secondary brand accent; not small text on white |
| Maritime gold | `#C6A36A` | Identity and certificate attention accent; not small text on white |
| Light background | `#F4F7FA` | Workspace canvas |
| Slate gray | `#334155` | Body information |
| White | `#FFFFFF` | Surfaces |
| Muted text | `#52667A` | Supporting information |
| Border | `#D9E2EC` | Surface separation |
| Alert text | `#A73535` | Expired certificate attention |

Tokens are scoped to `.o_mg_maritime_workspace`; the addon does not replace
Odoo's global theme or override unrelated standard applications. Panels use a
16px radius, 24px main gap and a restrained shadow. Every state includes text;
color is supplementary. The SVG anchor is original project artwork.

The implementation uses the font stack installed by Odoo and the operating
system. No external font request or unlicensed bundled font is introduced.
Cairo/IBM Plex Sans Arabic may be approved and bundled later with their license
and tested rendering; their presence is not assumed.

## Information architecture

The entry action is `mg_maritime_dashboard.control_center`, under
`mg_maritime_core.menu_maritime_root`. The current workspace comprises:

1. Product identity, current selected companies and refresh timestamp.
2. Five true counters: active vessels, recorded available vessels, voyages in
   execution, certificates within company-specific alert horizons, and expired
   certificates. Each counter opens the same source domain in a standard view.
3. Vessel operating-state distribution and recorded available share. This share
   is a current record ratio; it is not time-based utilization or legal readiness.
4. The next six planned departures, ordered by planned departure and ID, with
   vessel, company, current workflow state and a native voyage-form drilldown.
5. Working links to vessel, voyage, port/terminal and certificate records.
6. Each company's configured certificate horizon and a Settings Administrator
   link to the current company's horizon form.

Future application areas — Chartering Desk, Estimation, Cargo, Technical, Crew,
QHSE, Financial and Treasury workspaces — must expose working business actions
only after their models, authorization and tests exist. They are documented in
the backlog rather than presented as clickable but inactive product screens.

## Interaction and access

The workspace uses native action and ORM services. There is no alternate
authentication system or public JSON endpoint. Server methods require the
operations group and read access to every underlying model. Explicit enabled
company and visible-vessel domains complement the underlying record rules.
No `sudo()` or financial reads are used. An unauthorized context cannot enable a
company the user does not belong to. Settings mutation requires the native
Settings Administrator group and standard company write access.

All controls are semantic buttons or navigation regions. Tab order follows
document order; visible keyboard focus uses a three-pixel outline. Empty and
error states give an actionable refresh or native register link. Refresh is
disabled while loading; no count is replaced by a guessed value on failure.
Dates use Odoo's locale and timezone formatting. Identity names and voyage
references remain the stored business identifiers.

## Responsive, RTL and accessibility behavior

The desktop metric grid has five columns, changing to three below 1100px and
two below 700px. The two-panel operating picture becomes one column below
700px. Register navigation changes from four to two to one column. Long
company and vessel names wrap. Layout uses logical spacing and `text-align:
start`; directional arrows mirror in RTL. Reduced-motion preferences disable
decorative movement. Background and accent colors never carry meaning alone.

English is the source language and Arabic translations are supplied for all
workspace strings. Arabic activation uses standard Odoo language settings;
no custom language router is added. Actual Arabic translations, desktop and
mobile rendering, overflow, keyboard interaction and action navigation must be
tested and recorded separately. Source layout and PO syntax alone do not prove
visual acceptance or accessibility conformance.

## Required acceptance evidence

| Requirement | Observable acceptance |
|---|---|
| MG-UX-01 live counters | Card count equals the number of records in its opened domain. |
| MG-UX-02 isolation | A second company and vessel-specific restricted records do not appear or contribute to counts. |
| MG-UX-03 desktop | No clipped headings or horizontal overflow at 1440px viewport. |
| MG-UX-04 mobile | All controls reachable at 390px width; panels collapse and no horizontal overflow. |
| MG-UX-05 Arabic | Arabic locale displays RTL text and logical layout, with date formatting and readable labels. |
| MG-UX-06 interactions | Every card, register link and departure opens the corresponding native action. |
| MG-UX-07 settings | An ordinary operator cannot call or mutate alert settings through RPC; an authorized administrator can. |
| MG-UX-08 empty state | Empty company scope displays zero counters and meaningful empty-state copy, not sample data. |

Backend tests reside in `mg_maritime_dashboard/tests/test_dashboard.py`.
Actual browser/asset and Enterprise results are reported by the phase release
evidence. No requirement here is classified **Accepted** without owner UAT.

## Executed foundation visual verification

The native Odoo page was rendered in system Chromium at 1440×1080 and 390×844
for English and Arabic. The translated title, computedLTR/RTL direction, five
realmetric buttons, four native list drilldowns, keyboard activation andrefresh
passed without page JavaScript errors or horizontal workspace overflow. Mobile
lower navigation was scrolled and captured. Screenshots use disposable fixture
records; they are not production fleet evidence. See `evidence/mms-ui-results.json`
and `evidence/mms-desktop-ar.png`.

Selected normal text tokens have contrast at least4.5:1 on the card/background;
teal used for large metrics/focus meets3:1. This is not a complete WCAG or assistive
technology certification. No external font was required. LocalArabicCSS compilation
used user-installed `rtlcss` because that binary was initially absent; verify it
when configuring a non-Odoo.sh development server.

## MG-SP03 native Vessel360 surface

The inherited vessel form uses scoped maritime SCSS, a navy/teal heading and
Odoo native smart buttons, tabs, lists and dialogs. Native More navigation keeps
large button sets usable on smaller widths. Eight actual form renders cover
EN/AR desktop/mobile with no horizontal overflow or JavaScript errors. The
contract workflow uses real independent approval, manager activation and a
controlled amendment dialog; future-domain placeholders are not displayed.

## SP04 native workspaces

Chartering Desk and Voyage Estimation use native list, form, Kanban, graph and pivot views with scoped commercial SCSS tokens. Forms show the actual quote, covered vessels, approval history, operational quantities, explicit TCE methodology, version lineage and accessible posted analytic result. Native Vessel360 links open actual fixture/study records. Count graphs avoid adding incomparable study currencies. Undefined unit indicators are labeled through computed availability flags. Bilingual and responsive runtime evidence is a separate verification gate.

## MG-SP05 native Voyage Control Center

The voyage bridge uses scoped navy/teal/gold maritime SCSS with logical spacing and native Odoo fonts. Native list/Kanban/calendar/graph/pivot/forms show real voyages, while passage, port call, report and evidence forms keep distinct status bars and planned/actual clocks. Currency amounts are not summed across currencies in counts/graphs. Existing voyage XML IDs and native access-driven navigation are retained.

Forms expose real readiness inspection, report filing/correction, planning-capture dialogs and immutable history links. A saved draft report provides native binary evidence upload; filing freezes the source. Planning values are labelled as estimate-based evidence, and administrative close is visibly distinct from future financial closing. Bilingual desktop/mobile rendering and actual operations are checked by `scripts/sp05_ui_smoke.mjs`; only document26 records actual passed results. No map, optimizer, offline interface or complete accessibility certification is inferred.

## MG-SP06 Cargo Operations Workspace

The cargo bridge keeps native shipment/line/allocation forms and adds real physical-package, loading/discharging and survey navigation. Planned source quantities and effective filed observations are labelled separately; kg source and tonne allocation/observation units remain visible. Readonly commitment and filing states explain why fields/files cannot change. Correction actions lead to a reasoned new draft, with predecessor/actor/time/evidence available for review.

Scoped maritime SCSS, native controls, logical spacing and actual English/Arabic term export/import follow the existing design system. No stowage geometry, map or certified stability output is drawn from invented data. Native bilingual desktop/mobile rendering, action correctness and file behavior require their own root-coordinated runtime evidence; source views are not user acceptance.
