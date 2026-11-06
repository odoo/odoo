# Pass the values as arguments of `_t()`

A `_t()` string is a static literal: the values go in as arguments, named when there
are several, and a list goes in as it is.

```js
// good: named placeholders, the translator can move them
msg = _t("%(count)s records imported by %(user)s", { count, user: user.name });
// good: a list argument is formatted per language ("a, b and c")
msg = _t("Missing fields: %s", missingNames);

// bad: the translator cannot reorder positional placeholders
msg = _t("%s records imported by %s", count, user.name);
// bad: the join ignores the language of the user
msg = _t("Missing fields: %s", missingNames.join(", "));
```

The why is the same as in Python: see
[Translate only static literals](../../odoo-guidelines/guidelines/translations.md#translate-only-static-literals)
of odoo-guidelines.

# Translate one whole sentence per case

A translated sentence, in `_t()` or in the text of an Owl template, takes no translated
keyword in a placeholder (a status, a record type). Write one complete literal per case
and pick it in code. In a template, the text around a `t-out` is exported as a term of
its own: a `t-if` branch holds only a sentence with no value in it, and a sentence that
carries a value is built with `_t()` and output whole with `t-out`.

```js
// good
title = isAway ? _t("%(name)s is away", { name }) : _t("%(name)s is online", { name });

// bad: the sentence cannot agree with the word injected in it
title = _t("%(name)s is %(status)s", { name, status: isAway ? _t("away") : _t("online") });
```

The why and the exceptions are the same as in Python: see
[Translate one whole sentence per case](../../odoo-guidelines/guidelines/translations.md#translate-one-whole-sentence-per-case)
of odoo-guidelines.

# Write one string per count: 0, 1 and more

Never put a count before a noun written only in its plural form. Write one complete
literal each for 0, 1 and more, and pick it in code.

```js
// good
if (!count) {
    label = _t("No book borrowed");
} else if (count === 1) {
    label = _t("1 book borrowed");
} else {
    label = _t("%(count)s books borrowed", { count });
}

// bad: shows "1 books borrowed"
label = _t("%(count)s books borrowed", { count });
```

The why and the exceptions are the same as in Python: see
[Write one string per count: 0, 1 and more](../../odoo-guidelines/guidelines/translations.md#write-one-string-per-count-0-1-and-more)
of odoo-guidelines.

# Translate a text prop with `.translate`

A component prop is an expression, so a string literal given to it is not exported.
A prop that holds text the user reads takes the `.translate` suffix: the value is
then a plain string, exported and translated. The attributes of HTML elements that
the user reads (`title`, `placeholder`, `aria-label`, `alt`, `label`, `data-tooltip`)
are translated with no suffix.

```xml
<!-- good -->
<DocumentationLink path="'/applications/general/export_import_data.html'" label.translate="Documentation"/>

<!-- bad: "Documentation" is never exported -->
<DocumentationLink path="'/applications/general/export_import_data.html'" label="'Documentation'"/>
```

# Keep HTML out of a translated string

A `_t()` string holds the words only: the tags go in as `markup` placeholders.

```js
// good
text = _t("Press %(open_samp)sEnter%(close_samp)s to send", {
    open_samp: markup`<samp>`,
    close_samp: markup`</samp>`,
});

// bad: the translator can break the tag, and every translation is trusted as HTML
text = markup(_t("Press <samp>Enter</samp> to send"));
```

The why is the same as in Python: see
[Keep HTML out of a translated string](../../odoo-guidelines/guidelines/translations.md#keep-html-out-of-a-translated-string)
of odoo-guidelines.
