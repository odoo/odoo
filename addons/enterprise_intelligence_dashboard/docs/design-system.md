# Implemented design system

The written brief and the three supplied image references define the palette, density and information hierarchy. The compact presentation has been rebuilt around these references. Screenshots in `evidence/` show the actual local native Spreadsheet renderer using an empty business database; chart frames without plotted data are intentional.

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

The default executive presentation uses nine top cards, thirteen bottom cards, a left exception rail and a three-column/two-row panel grid. Inventory uses fifteen top cards and two columns/three rows beside its rail. Warehouse uses ten plus seven top cards and a three-column/two-row grid. The sidebar is 105px and the shell is compact at 1280×720. Pale cards, thin gold borders, native charts and the same live Spreadsheet model replace the previous large-card layout. Arabic strips and navigation reverse direction. The original twelve-column worksheet remains available through the Spreadsheet toggle. The OWL shell follows native Odoo RTL CSS; a local test server needs Odoo's standard `rtlcss` executable. The Spreadsheet grid itself is a native LTR coordinate canvas and does not claim full RTL mirroring.

Use licensed Arabic fonts only when supplied/deployed by the customer. The baseline inherits Odoo/system fonts and loads no external font service. Header numbers use tabular numerals. Native Spreadsheet owns canvas typography, tooltips, chart rendering, loading and source error behavior.

Components: native scorecards, native Odoo line/bar/pie charts, formula audit rows, operational pivot tables, global relation/date filters, native mobile figure layout, source-record list/form actions, a scoped OWL executive header and scoped SCSS navigation. The custom scorecard plugin uses the pivot's native filtered domain. Derived profitability cards inspect the income basis; direct-cost records have a separate card.

No trend/target badge is fabricated when comparison or approved target data is absent. Stock pie charts divide current value by mutually exclusive category; stock/current/incoming/outgoing quantities are never represented as one partition. Desktop screenshots and viewport geometry establish the implemented layout, not pixel-identical business figures or production performance. Missing data never produces a copied reference number.
