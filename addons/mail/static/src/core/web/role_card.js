import { useVisible } from "@mail/utils/common/hooks";

import { Component, signal, t, useProps } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

export const ROLE_MEMBERS_LIMIT = 20;

export class RoleCard extends Component {
    static template = "mail.RoleCard";

    hasMore = signal(false);
    loadMoreRef = signal.ref();
    /** @type {ReturnType<typeof signal<import("models").ResPartner[]>>} sorted by name */
    members = signal([]);

    setup() {
        this.props = useProps({
            close: t.function([]),
            roleId: t.number(),
            // the title until the server sends the role, and the name in the notification
            name: t.string(),
        });
        this.notification = useService("notification");
        this.store = useService("mail.store");
        this.role = this.store["res.role"].insert({ id: this.props.roleId });
        useVisible(this.loadMoreRef, (isVisible) => isVisible && this.loadMore());
        this.loadMore();
    }

    async loadMore() {
        if (this.isLoading) {
            return;
        }
        this.isLoading = true;
        try {
            const { partners } = await this.store.fetchStoreData(
                "/mail/role/members",
                {
                    role_id: this.props.roleId,
                    exclude_ids: this.members().map((partner) => partner.id),
                    limit: ROLE_MEMBERS_LIMIT,
                },
                { requestData: true }
            );
            if (!this.members().length && !partners.length) {
                // a role always has members: it was deleted or archived since it was mentioned
                this.notification.add(
                    _t('The role "%(role_name)s" might not exist anymore.', {
                        role_name: this.props.name,
                    }),
                    { type: "warning" }
                );
                this.props.close();
                return;
            }
            this.members.set([...this.members(), ...partners]);
            // a full page means there may be more
            this.hasMore.set(partners.length === ROLE_MEMBERS_LIMIT);
        } finally {
            this.isLoading = false;
        }
    }
}
