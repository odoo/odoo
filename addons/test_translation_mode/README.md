# Translate mode

Translate mode shows translators where each text of the interface comes from.
Each text is linked to its term: the module it belongs to and its source, as
written in the code. A side panel lists the terms of the screen and tells which
ones are untranslated. Hovering a text shows a card with a link to translate it
on Weblate.

Activate it with `?debug=translate` in the URL, or from the command palette.
Only internal users can activate it (`_handle_debug` in `models/ir_http.py`).
Their session keeps it once logged out, e.g. in the attendance kiosk.
Outside of translate mode, the module does nothing.

The words used in the code (term, marker, occurrence...) are defined in
[GLOSSARY.md](GLOSSARY.md).

## How a text goes through translate mode

1. **The server marks it.** In translate mode, every translatable text sent to
   the browser starts with an invisible marker. The marker holds the id of the
   term, a hash of its module and source (`tools/markers.py`). On the server, a
   marked text compares as the text without its marker (a `MarkedStr`), so code
   comparing it with a stored value behaves as usual.
2. **The browser finds the markers.** It scans the page for them
   (`static/src/scan/`). The texts translated by the JavaScript itself are
   marked in the browser (`static/src/core/markers.js`).
3. **The browser asks the server what the terms are.** For each term, the server
   reads the source, the translation and its state from the .pot and .po files
   of the modules (`models/test_translation_mode_resolver.py`,
   `controllers/resolve.py`), and builds the link to Weblate
   (`tools/weblate.py`). The links go to Odoo's Weblate, unless the system
   parameter `test_translation_mode.translation_url` gives another one. The
   files are read once, and kept until the server restarts or a module is
   installed or updated: a .po file changed on disk is seen after that.
4. **The panel, the hover cards and the outlines show them**
   (`static/src/ui/`).

Some texts have no marker, e.g. a value copied from a translated one. The
browser looks those up by their text instead, unless they look like data
(record names, user content...).

## Where things are

### Server

- `tools/mode.py`: whether the current request is in translate mode.
- `tools/markers.py`: the format of the markers, and how to mark and strip a
  value. The terms marked by the server are kept per database, on its registry
  (`get_marked_terms`).
- `tools/patches.py`: the framework functions every text goes through: `_()`,
  the values of translated fields, field labels and selections, the pages
  rendered by the server. They are patched for the whole server process, so
  each patch first checks that the module is installed in the database at
  hand.
- `tools/record_terms.py`: the module of a record, to mark its values.
- `models/`: what the patches can't reach. The `translate` debug mode
  (`ir_http.py`), views and their cache (`base.py`, `ir_ui_view.py`,
  `ir_qweb.py`), menus (`ir_ui_menu.py`), reports (`ir_actions_report.py`) and
  the resolver (`test_translation_mode_resolver.py`).

### Browser

Only a small part is loaded on every page: `static/src/core/`, and the start of
the scan (`canvas_texts.js`, `unmarked_texts.js`), which records the canvases
and the server strings before the rest is loaded. In the web client, the
report dialog is loaded too (`report/`). The loader
(`core/loader.js`) loads the rest, the bundle `test_translation_mode.assets`, in
translate mode only.

- `core/`: whether the page is in translate mode (`mode.js`), the markers and
  the terms the JavaScript marks (`markers.js`), the geometry of the page
  (`page.js`), the command palette entry (`commands.js`) and the loader.
- `scan/`: finding the terms in the page (`scan.js`), on canvases
  (`canvas_texts.js`), and the unmarked texts worth looking up
  (`unmarked_texts.js`).
- `resolve/`: asking the server what the terms are.
- `ui/`: the translate mode service (`translate_mode_service.js`), which
  connects everything and holds the state, and what it shows: the panel, the
  hover cards and the outlines.
- `html_field/`, `report/`, `spreadsheet/`: other apps. The HTML fields, the
  reports (shown as HTML in a dialog) and the spreadsheets.

## Keeping the markers inside translate mode

Markers must never leave translate mode. Each exit is guarded where texts go
through it.

- **Stored values.** Stripped from the values of stored text and JSON fields,
  whatever the way they are set (`convert_to_cache` in `tools/patches.py`), and
  from the translations of the translations dialog (`models/base.py`).
- **Cached values.** Never marked inside an ormcache (`tools/patches.py`),
  except views, templates and field descriptions. Those are cached apart
  under the marking context key (see `tools/mode.py`). Menus are marked on a
  copy of their cache (`models/ir_ui_menu.py`).
- **Files.** Stripped from text attachments and from the Office files built in
  translate mode (`models/ir_attachment.py`). Never marked in PDF and text
  reports (`models/ir_actions_report.py`), nor in the requests producing files,
  like exports (`is_document_request` in `tools/mode.py`). What the browser
  posts to those requests is stripped too (`models/ir_http.py`). The files
  built on the fly by other requests, e.g. an .ics file, are stripped when sent
  for download, whatever their route (`_post_dispatch` in `models/ir_http.py`).
- **Bus notifications.** Always stripped: they are stored as text before being
  sent (`convert_to_cache` in `tools/patches.py`).
- **In the browser.** Kept out of what is copied (`ui/clipboard.js`), of what
  the HTML editor saves (`html_field/html_field_patch.js`) and of spreadsheet
  exports (`spreadsheet/export_patch.js`). The texts the browser draws
  itself, like the tab title and tooltips, are stripped once read
  (`scan/scan.js`), and so are the texts drawn on canvases
  (`scan/canvas_texts.js`).

Some exits can't be guarded in one place: PDFs drawn by code, or calls to
other services (carriers, payment providers...). The panel warns translators
not to do real work in translate mode.

Translate mode applies to the whole browser session. Tabs opened before it was
turned on get marked texts without the panel: they should be reloaded.

## Known limitations

- **Comparing texts in the browser.** On the server, a marked text compares as
  the text without its marker. In the browser, a text translated by `_t` is a
  plain string starting with the marker of the module translating it. So code
  comparing the texts translated by two modules finds them different in
  translate mode, and may show something else. E.g. the invoice button of
  `l10n_vn_edi_viettel_pos` compares its own "Reprint Invoice" with the one of
  `point_of_sale`.
- **Databases that ran version 1.0.** It stored invisible metadata in the
  translations, and the source as the translation of untranslated terms.
  Updating the module doesn't remove them. Reload the translations with
  overwrite (Settings > Languages > Update, with "Overwrite existing terms", or
  `-u all --i18n-overwrite`), or use a new database. Translations edited in the
  database, and texts copied from translations, keep the old metadata.

## Tests

- `tests/test_markers.py`: the markers themselves.
- `tests/test_marking.py`: what the server marks.
- `tests/test_no_leaks.py`: what must never keep markers, and the isolation of
  databases.
- `tests/test_resolver.py`: the resolver and its routes.
- `tests/test_ui.py`: the two tours of `static/tests/tours/` (the web client end
  to end, and spreadsheet exports), and the bundles of the apps shown without the
  web client.
- `static/tests/*.test.js`: the hoot tests of the browser part.

Run the Python tests and the tours with `--test-tags /test_translation_mode`, and
the hoot tests with `--test-tags /test_translation_mode:WebSuite.test_unit_desktop`.
