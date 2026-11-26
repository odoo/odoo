/** @odoo-module ignore */

/**
 * Keep the debug mode of the session, as written in the page by web.layout,
 * before the module loader clears it (it keeps only the one in the URL).
 *
 * Pages without session info need it to stay in translate mode when opened
 * without `?debug=translate`, e.g. the attendance kiosk opened from its menu.
 * The redirection drops the URL's debug mode, and the logout keeps the session's one.
 *
 * It is a plain script, placed before the module loader (see the manifest), so it is not in core/:
 * the bundles holding core/ also hold the module loader, and would hold it twice.
 */
(function (odoo) {
    // A page loading a second bundle that holds this file runs it again,
    // after the loader of the first one cleared the debug mode.
    // The value kept the first time is then the right one.
    if (!odoo.loader) {
        odoo.__translate_mode_session_debug__ = odoo.debug || "";
    }
})((globalThis.odoo ||= {}));
