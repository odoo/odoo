# Glossary

The words used in the code of translate mode, and what they mean there.

**Term**: a translatable text as written in the code (its *source*), with the
module it belongs to. A term has an id, which is a hash of its module and
source (`make_term_id`, `makeTermId`). Its marker is made by
`make_marker`/`makeMarker`, which also record the term as marked.

**Marker**: invisible characters put at the start of a text in translate mode
(or before each text inside a term with markup), holding the id of its term. The browser draws nothing for them. On the server,
a marked text compares as the text without its marker (a *MarkedStr*).

**Marking**: adding markers to the texts sent to the browser. The server marks
what it translates. In the browser, `markers.js` marks what the JavaScript
translates (the *browser-marked terms*, which the server can't know when they
are in no .pot file).

**Marking context key**: the context key under which views, templates and
field descriptions are marked (`MARKING_CONTEXT_KEY`). They are cached, so
they are marked inside an ormcache, and the key keeps their marked versions
apart from the plain ones.

**Unmarked text**: a text shown in the page without a marker. It may be a term
translated without marking it, or data (user content, names...).

**Unmarked id**: the id given to an unmarked text in the browser, made from
its text (`getUnmarkedId`). The term index and the resolved terms use it as
they use a term id, so an unmarked text is listed like a term.

**Server string**: a string the browser received as data from the server
(record values, the user's name...). An unmarked text that is a server string
is not looked up (see `unmarked_texts.js`).

**Browser text**: a text the browser draws itself, outside of the page: the
tab title, native tooltips, the options of native selects. Its markers are
taken out once read, or the browser would draw them.

**Scan**: finding the markers and the unmarked texts in the page, and where
each one is shown. Its result is the *term index*.

**Occurrence**: an element showing a term, and the *place* where it shows it.

**Place**: where an element shows a term. It is an attribute (named after it,
e.g. `aria-label`), or one of the places of `PLACE_NAMES` in `scan.js` (its
text, an input value, an option, a canvas, the tab title, an HTML field).
Hover cards only show the terms of some places.

**Resolving**: finding the module, source, translation, state and Weblate link
of a term, from its id or, for an unmarked text, from its text. Done by
`TermResolver` in the browser and `test_translation_mode.resolver` on the server.

**Hint**: a module an unmarked text most likely comes from. The hints are the
modules of the terms marked in the same document, the most frequent first.

**Hover card**: the card shown next to the text under the pointer, listing
the terms of that text with a link to each on Weblate. `HoverCards` decides
which card is shown, when, and where.

**Term row**: the row of a term, in the panel or in a hover card.

**Selected term**: the term clicked in the panel. The page scrolls to it and
outlines it.

**Outline**: the frame drawn around the texts of the selected term, or of the
terms of the hover card. With "Outline all", it is drawn around every text
needing attention.

**State**: what a resolved term needs. *Translated*, *untranslated*,
*unknown* (not in the .pot file of its module, shown as "Not on Weblate") or
*ignored* (nothing to translate, as in a text without letters, an unmarked
text found in no module, which is most likely data, or a term in no .pot file
that another server process marked). A term not resolved yet is *pending*.

**Layer**: an element shown in the top layer of the browser, above everything
in the page. The outlines and the hover card are drawn in layers (see
`top_layer.js`).
