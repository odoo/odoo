# Translate only static literals

Translate only **static literals**, passing interpolation values as
arguments; in model code the current API is `self.env._(...)`.

```python
# good
raise UserError(self.env._("Record %s cannot be modified", record.display_name))

# good (several variables): name them so translators keep them straight
msg = self.env._("%(count)s records imported by %(user)s", count=len(records), user=user.name)

# good: a list argument is formatted per language ("a, b and c")
raise UserError(self.env._("Missing fields: %s", missing_names))

# bad (formats before the lookup): the dynamic string matches no exported term
raise UserError(self.env._("Record %s cannot be modified" % record.display_name))

# bad (formats after the lookup): bypasses placeholder validation and reordering
raise UserError(self.env._("Record %s cannot be modified") % record.display_name)

# bad: manual join ignores the user's language and its list rules
raise UserError(self.env._("Missing fields: %s", ", ".join(missing_names)))

# bad (several variables, positional): the translator cannot reorder them
msg = self.env._("%s records imported by %s", len(records), user.name)
```

## Why

- Translations are looked up at runtime by the exact string `_()` receives. A
  string formatted inside `_()` (`%`, `+` with a value, f-string) is not the
  exported literal, so it finds no translation; an f-string is not even
  exported.
- Named placeholders let translators reorder words per language; passing them
  as `_()` arguments lets the framework validate them per translation and
  apply Markup-aware escaping (post-lookup `%` formatting loses that safety).

## Exceptions and notes

- Bare `_` (imported from `odoo`) guesses the environment from the caller's
  frame, and the result can be surprising: use it only where `self.env` is not
  available.
- Never call `_()` at module or class level: it runs at import time with no
  user language and silently doesn't translate. Translate inside the method
  when you can; if a module-level constant is unavoidable, make it lazy
  (`_lt = LazyTranslate(__name__)`; `LABEL = _lt("...")`) and resolve it where
  the language is known, by passing it through `self.env._(LABEL)`.
- Field *values* are translated via the field's `translate` flag, never `_()`.
- Use `%` placeholders, never `.format()`: the translator writes the format
  string, and a replacement field like `{user.env.cr.dbname}` reads any
  attribute of the arguments.

# Translate one whole sentence per case

A translated sentence takes no translated keyword in a placeholder (a state, a
document type, "exactly" or "at most"). Write one complete literal per case and
pick it in code.

```python
# good
if book.kind == "magazine":
    msg = self.env._("Your magazine %(name)s is ready.", name=book.name)
else:
    msg = self.env._("Your book %(name)s is ready.", name=book.name)

# bad: the sentence cannot agree with the word injected in it
kind = self.env._("magazine") if book.kind == "magazine" else self.env._("book")
msg = self.env._("Your %(kind)s %(name)s is ready.", kind=kind, name=book.name)
```

## Why

Articles, adjectives and verbs agree with the noun they go with: in French
"livre" is masculine and "revue" feminine ("Votre livre est prêt", "Votre revue
est prête"). The translator of a shared sentence does not know which word will
fill it, and can write only one ending.

## Exceptions

- A value that is data, not grammar, stays a placeholder: a name, a reference,
  an amount already formatted, a list through `format_list`.
- The rule holds for the text of QWeb templates too, where the text around a
  `t-out` or a `t-field` is exported as a term of its own: a `t-if` branch
  holds only a sentence with no value in it. A sentence that carries a value
  is built with `_()` and output whole with `t-out`.

# Write one string per count: 0, 1 and more

Never put a count before a noun written only in its plural form. Write one
complete literal each for 0, 1 and more, and pick it in code.

```python
# good
if not count:
    msg = self.env._("No book borrowed")
elif count == 1:
    msg = self.env._("1 book borrowed")
else:
    msg = self.env._("%(count)s books borrowed", count=count)

# bad: shows "1 books borrowed"
msg = self.env._("%(count)s books borrowed", count=count)
```

In a QWeb template, the text around a `t-out` is a term of its own (see
[Translate one whole sentence per case](#translate-one-whole-sentence-per-case)):

```xml
<!-- good: borrowed_label is built whole with _() in Python -->
<t t-if="not count">No book borrowed</t>
<t t-else="" t-out="borrowed_label"/>

<!-- bad: exports "books borrowed" alone, shows "1 books borrowed" -->
<t t-out="count"/> books borrowed
```

## Why

`_()` has no plural API: the count picks the literal in code. English puts 0
with the plural ("0 books") and French with the singular ("0 livre"), so 0
takes a string of its own, and it can say it without a number ("No book
borrowed"). One string each for 0, 1 and more; the languages with more forms
(Polish, Arabic) get the plural form, the best the API offers today.

## Exceptions

- A count that cannot be 0 or 1 in its branch needs no other string ("and 3
  others" shown from 2 hidden items on). Showing the item itself is often
  better than "and 1 other".
- A label that puts the count after a colon is not a sentence and needs a
  single string: `self.env._("Books borrowed: %(count)s", count=count)`. It
  fits a column or a counter; a sentence the user reads (a notification, an
  empty state) keeps one string per case.

# Never show a repr to the user

A user-facing string takes the value as the user knows it, never its Python
`repr()`: no `repr()`, `%r` or `!r` in the arguments of `_()`.

```python
# good: a list argument is formatted per language ("a, b and c")
raise UserError(self.env._("These numbers are not valid: %s", invalid_numbers))

# bad: shows "['+32 1', '+32 2']", with the quotes and the brackets of Python
raise UserError(self.env._("These numbers are not valid: %s", repr(invalid_numbers)))
```

A repr is for a log or a developer error, where the type of the value matters.

# Keep HTML out of a translated string

A translated string holds the words only: the tags go in as placeholders, or
around the translated text.

```python
# good: the tags are placeholders, the translator sees no HTML
body = self.env._(
    "Your order is %(b_start)sconfirmed%(b_end)s.",
    b_start=Markup("<b>"),
    b_end=Markup("</b>"),
)

# good: the tag wraps the whole translated text
body = Markup("<strong>%s</strong>") % self.env._("Invoice imported")

# bad: the translator can break the tag, and every translation is trusted as HTML
body = Markup(self.env._("Your order is <b>confirmed</b>."))
```

## Why

- A translator who changes a tag, a class or an attribute breaks the page, and
  nothing checks it.
- A string that is not `Markup` is escaped where it is shown: its tags show as
  text. Wrapping the translation in `Markup()` trusts every translation, which
  opens an injection.

# No `_()` in the code of an XML record

The code of a server action, a cron or any other XML record is not exported: a
string translated there stays in English. Move the code that shows text into a
model method, and call it from the record.

```xml
<!-- good: the message is raised by action_open_accrual_wizard() in Python -->
<field name="code">action = records.action_open_accrual_wizard()</field>

<!-- bad: "Please select at least one item from the list." is never exported -->
<field name="code">
if not records:
    raise UserError(env._("Please select at least one item from the list."))
action = records.action_open_accrual_wizard()
</field>
```
