import { useDebounced } from "@web/core/utils/timing";

import { Component, onWillUpdateProps, signal, t, useProps } from "@odoo/owl";

/**
 * Search input of x2many lists having the "searchable" attribute. It notifies
 * the query to search once the user stops typing, or presses Enter.
 */
export class X2ManySearchBar extends Component {
    static template = "web.X2ManySearchBar";
    props = useProps({
        query: t.string(),
        onSearch: t.function(),
    });
    value = signal(this.props.query, { type: t.string() });
    inputRef = signal.ref();

    setup() {
        this.debouncedSearch = useDebounced(() => this.search(), 300);
        this.lastPropQuery = this.props.query;
        this.lastSubmittedQuery = this.props.query;
        this.pendingCount = 0;
        onWillUpdateProps(({ query }) => {
            // the search may be changed from outside (e.g. "Show all lines" of sections)
            if (query !== this.lastPropQuery) {
                this.lastPropQuery = query;
                if (!this.pendingCount && query !== this.lastSubmittedQuery) {
                    this.lastSubmittedQuery = query;
                    this.value.set(query);
                }
            }
        });
    }

    async search() {
        this.debouncedSearch.cancel();
        const query = this.value().trim();
        this.lastSubmittedQuery = query;
        this.pendingCount++;
        let applied;
        try {
            applied = await this.props.onSearch(query);
        } finally {
            this.pendingCount--;
        }
        if (applied === false && !this.pendingCount) {
            this.lastSubmittedQuery = this.props.query;
            this.value.set(this.props.query);
        }
    }

    clear() {
        this.value.set("");
        this.inputRef()?.focus();
        this.search();
    }

    /**
     * @param {KeyboardEvent} ev
     */
    onKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            this.search();
        } else if (ev.key === "Escape" && this.value()) {
            ev.stopPropagation();
            this.clear();
        }
    }
}
