import { PopoverCard } from "@mail/core/common/popover_card/popover_card";
import { useVisible } from "@mail/utils/common/hooks";

import { Component, signal, t, useProps } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

export const ROLE_MEMBERS_LIMIT = 20;

export class RoleCard extends Component {
    static template = "mail.RoleCard";
    static components = { PopoverCard };

    hasMore = signal(false);
    loadMoreRef = signal.ref();
    /** @type {ReturnType<typeof signal<import("models").ResPartner[]>>} */
    members = signal([]);

    setup() {
        this.props = useProps({
            close: t.function([]),
            roleId: t.number(),
            name: t.string(),
        });
        this.notification = useService("notification");
        this.store = useService("mail.store");
        useVisible(this.loadMoreRef, (isVisible) => isVisible && this.loadMore());
        this.loadMore();
    }

    role() {
        return this.store["res.role"].get(this.props.roleId);
    }

    async loadMore() {
        if (this.isLoading) {
            return;
        }
        this.isLoading = true;
        try {
            const isFirstPage = !this.members().length;
            const { partners, role } = await this.store.fetchStoreData(
                "/mail/role/members",
                {
                    role_id: this.props.roleId,
                    offset: this.members().length,
                    limit: ROLE_MEMBERS_LIMIT,
                },
                { requestData: true }
            );
            if (isFirstPage && !partners.length) {
                const message = role
                    ? _t('The role "%(role_name)s" has no members.', { role_name: role.name })
                    : _t('The role "%(role_name)s" no longer exists.', {
                          role_name: this.props.name,
                      });
                this.notification.add(message, { type: "warning" });
                this.props.close();
                return;
            }
            // a member added meanwhile shifts the pages: one already shown may come again
            const newMembers = partners.filter((partner) => !this.members().includes(partner));
            this.members.set([...this.members(), ...newMembers]);
            this.hasMore.set(partners.length === ROLE_MEMBERS_LIMIT);
        } finally {
            this.isLoading = false;
        }
    }
}
