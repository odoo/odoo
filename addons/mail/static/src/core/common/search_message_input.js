import { MessageSearchPlugin } from "@mail/core/common/message_search_plugin";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, t, useListener, usePlugin, useProps } from "@odoo/owl";
import { SearchInput } from "@mail/core/common/search_input";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";

/**
 * @typedef {Object} SearchFilter
 * @property {string|undefined} id value sent as `search_filter` to `_message_fetch` (`undefined` = All)
 * @property {TranslatedString} name
 */

/**
 * Supported message search filters for `_message_fetch`.
 * Keep in sync with `MESSAGE_SEARCH_FILTERS` in `mail/models/mail_message.py`.
 *
 * @type {SearchFilter[]}
 */
export const MESSAGE_SEARCH_FILTERS = [
    { id: undefined, name: _t("All") },
    { id: "messages", name: _t("Messages") },
    { id: "notes", name: _t("Notes") },
    { id: "activities", name: _t("Activities") },
    { id: "changes", name: _t("Changes") },
];

export class SearchMessageInput extends Component {
    static template = "mail.SearchMessageInput";
    static components = { Dropdown, DropdownItem, SearchInput };

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.store = usePlugin(StorePlugin);
        this.MESSAGE_SEARCH_FILTERS = MESSAGE_SEARCH_FILTERS;
        this.messageSearch = usePlugin(MessageSearchPlugin);
        this.props = useProps({
            closeSearch: t.function([]).optional(),
            thread: t.instanceOf(this.store["mail.thread"]),
        });
        useListener(
            window,
            "keydown",
            (ev) => {
                if (ev.key === "Escape") {
                    this.props.closeSearch?.();
                }
            },
            { capture: true }
        );
    }

    /** @param {SearchFilter} searchFilter */
    onChangeSearchFilter(searchFilter) {
        if (searchFilter.id !== this.messageSearch.searchFilter()) {
            this.messageSearch.searchFilter.set(searchFilter.id);
        }
    }

    get inputPlaceholder() {
        return _t("Search %(threadName)s", { threadName: this.props.thread.displayName });
    }
}
