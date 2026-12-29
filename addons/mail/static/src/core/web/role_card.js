import { PopoverCard } from "@mail/core/common/popover_card/popover_card";
import { useVisible } from "@mail/utils/common/hooks";
import { LIST_LOADER_STATUS, ListLoader } from "@mail/utils/common/list_loader";

import { Component, signal, t, useProps } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

export const ROLE_MEMBERS_LIMIT = 20;

export class RoleCard extends Component {
    static template = "mail.RoleCard";
    static components = { PopoverCard };

    loadMoreRef = signal.ref();
    /** @type {ReturnType<typeof signal<import("models").ResPartner[]>>} */
    members = signal([]);

    setup() {
        this.props = useProps({
            close: t.function([]),
            roleId: t.number(),
            name: t.string(),
        });
        this.store = useService("mail.store");
        this.loader = new ListLoader({
            fetch: (params) => this.fetchMembers(params),
            getKnownIds: () => this.members().map((member) => member.id),
            limit: ROLE_MEMBERS_LIMIT,
        });
        useVisible(this.loadMoreRef, (isVisible) => isVisible && this.loadMore());
        this.loadMore();
    }

    role() {
        return this.store["res.role"].get(this.props.roleId);
    }

    hasMore() {
        return this.loader.state.older === LIST_LOADER_STATUS.IDLE;
    }

    /** @param {import("@mail/utils/common/list_loader").ListLoaderParams} params */
    async fetchMembers(params) {
        const { partners, role } = await this.store.fetchStoreData(
            "/mail/role/members",
            { role_id: this.props.roleId, ...params },
            { requestData: true }
        );
        if (!params.exclude_ids && !partners.length) {
            const message = role
                ? _t('The role "%(role_name)s" has no members.', { role_name: role.name })
                : _t('The role "%(role_name)s" no longer exists.', {
                      role_name: this.props.name,
                  });
            this.store.notification.add(message, { type: "warning" });
            this.props.close();
        }
        return partners;
    }

    async loadMore() {
        const isFirstPage = this.loader.state.older === LIST_LOADER_STATUS.NEW;
        try {
            const partners = await this.loader.load();
            if (partners) {
                this.members.set([...this.members(), ...partners]);
            }
        } catch (error) {
            if (isFirstPage) {
                this.props.close();
            }
            throw error;
        }
    }
}
