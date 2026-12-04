# Implemented design system

The written brief supplies the palette and information hierarchy. The three image references were absent, so exact visual matching remains unassessed. Screenshots in `evidence/` show the actual local native Spreadsheet renderer using an empty business database; chart frames without plotted data are intentional.

| Token | Value | Use |
|---|---|---|
| Primary navy | `#071426` | Executive header and workbook title |
| Secondary navy | `#10243B` | Sidebar and context strip |
| Royal blue | `#2457A7` | Data table headers |
| Gold | `#D4A843` | Active navigation, refresh action and headings |
| Champagne | `#F1D58A` | Secondary executive labels |
| Background | `#F3F5F8` | Analytical canvas |
| Cards | `#FFFFFF` | Native scorecards/charts |
| Text / muted | `#142033` / `#64748B` | Labels and methodology |
| Border | `#E2E8F0` | Structural separation |

The dashboard sheet uses twelve 100px columns, four scorecards per row and two charts per row. Arabic cards/charts reverse placement and labels align right. The OWL shell follows native Odoo RTL CSS; a local test server needs Odoo's standard `rtlcss` executable. The Spreadsheet grid itself is a native LTR coordinate canvas and does not claim full RTL mirroring.

Use licensed Arabic fonts only when supplied/deployed by the customer. The baseline inherits Odoo/system fonts and loads no external font service. Header numbers use tabular numerals. Native Spreadsheet owns canvas typography, tooltips, chart rendering, loading and source error behavior.

Components: native scorecards, native Odoo line/bar/pie charts, formula audit rows, operational pivot tables, global relation/date filters, native mobile figure layout, source-record list/form actions, a scoped OWL executive header and scoped SCSS navigation. The custom scorecard plugin uses the pivot's native filtered domain. Derived profitability cards inspect the income basis; direct-cost records have a separate card.

No trend/target badge is fabricated when comparison or approved target data is absent. Stock pie charts divide current value by mutually exclusive category; stock/current/incoming/outgoing quantities are never represented as one partition. Desktop screenshots do not establish visual acceptance against missing references or performance on production data.
