import { SearchInput } from "@mail/core/common/search_input";
import { SearchStatePlugin } from "@mail/utils/common/search_state_plugin";

import { Component, providePlugins, signal, t, usePlugin, useProps } from "@odoo/owl";

import { hasTouch } from "@web/core/browser/feature_detection";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { x2ManyCommands } from "@web/core/orm_plugin";
import { useService } from "@web/core/utils/hooks";

const SEARCH_LIMIT = 20;

/** Roles of a user on its avatar card. Administrators can add and remove them in place. */
export class AvatarCardRoles extends Component {
    static template = "mail.AvatarCardRoles";
    static components = { Dropdown, DropdownItem, SearchInput };

    /** @type {import("@odoo/owl").Signal<import("models").ResRole[]>} */
    initialRoles = signal([]);

    setup() {
        this.store = useService("mail.store");
        this.props = useProps({ user: t.instanceOf(this.store["res.users"]) });
        // the search input is the first item: keep typing in it when the results change
        this.navigationOptions = { shouldFocusFirstItem: !hasTouch() };
        providePlugins([SearchStatePlugin], {
            fetch: async (term) => {
                const roles = await this.searchRoles(term);
                if (this.search.searchTerm() === term) {
                    this.search.results.set(roles);
                }
                return roles.length > 0;
            },
            initialResults: () => this.initialRoles(),
        });
        this.search = usePlugin(SearchStatePlugin);
    }

    /** Same rights as managing the roles themselves. */
    get canEdit() {
        return Boolean(this.store.self_user?.is_admin);
    }

    /** Loads the list first: a bottom sheet takes the height of its content when it opens. */
    async beforeOpenPicker() {
        this.initialRoles.set(await this.searchRoles(""));
        this.search.reset();
    }

    /** @param {string} term */
    async searchRoles(term) {
        const roles = await this.store.orm.searchRead(
            "res.role",
            [["name", "ilike", term]],
            ["name"],
            { limit: SEARCH_LIMIT, order: "name" }
        );
        return this.store["res.role"].insert(roles);
    }

    /** @param {import("models").ResRole} role */
    hasRole(role) {
        return this.props.user.role_ids.includes(role);
    }

    /** @param {import("models").ResRole} role */
    async addRole(role) {
        const { user } = this.props;
        await this.store.orm.write("res.users", [user.id], {
            role_ids: [x2ManyCommands.link(role.id)],
        });
        user.role_ids.add(role);
    }

    /** @param {import("models").ResRole} role */
    async removeRole(role) {
        const { user } = this.props;
        await this.store.orm.write("res.users", [user.id], {
            role_ids: [x2ManyCommands.unlink(role.id)],
        });
        user.role_ids.delete(role);
    }
}
