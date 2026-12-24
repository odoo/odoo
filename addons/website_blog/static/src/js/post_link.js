/** @odoo-module **/

import publicWidget from "@web/legacy/js/public/public_widget";

// TODO: remove in master
publicWidget.registry.BlogPostLink = publicWidget.registry.postLink.extend({
    selector: "span:has(.fa-calendar-o) a",
});

publicWidget.registry.BlogArchivePostLink = publicWidget.registry.postLink.extend({
    selector: "select[name='archive']",
    events: {
        // In some browsers, opening a <select> triggers a click event.
        'change': '_onClickPost',
    },

    /**
     * @override
     */
    start() {
        // The template has an inline handler that would send a GET request too.
        this.el.oninput = null;
        return this._super(...arguments);
    },
});
