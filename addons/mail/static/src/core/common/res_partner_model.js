import { fields, Record } from "@mail/model/export";

import { imageUrl } from "@web/core/utils/urls";

const { DateTime } = luxon;

export class ResPartner extends Record {
    static _name = "res.partner";

    /** @type {boolean} */
    active;
    /** @type {string} */
    avatar_128_access_token;
    /** @type {string} */
    commercial_company_name;
    /** @type {string} */
    complete_name;
    country_id = fields.One("res.country");
    /** @type {string} */
    email;
    /** @type {string} */
    email_normalized;
    /**
     * function = job position (Frenchism)
     *
     * @type {string}
     */
    function;
    group_ids = fields.Many("res.groups", { inverse: "partners" });
    /** @type {number} */
    id;
    imStatusUI = this.computed(
        /** @returns {import("@mail/core/common/im_status_mixin").ImStatus} */
        () => {
            const userStatuses = this.user_ids.map((u) => u.imStatusUI);
            if (userStatuses.includes("online") || this.isBot) {
                return "online";
            } else if (userStatuses.includes("away")) {
                return "away";
            } else if (userStatuses.includes("busy")) {
                return "busy";
            } else if (userStatuses.includes("offline")) {
                return "offline";
            }
        }
    );
    /** @type {boolean | undefined} */
    is_company;
    /** @type {boolean} */
    is_public;
    main_user_id = fields.One("res.users");
    /** @type {string} token proving the mention right on this partner */
    mention_token;
    /** @type {string} */
    name;
    /** @type {string} */
    display_name;
    /** @type {string} */
    parent_name;
    /** @type {boolean | undefined} */
    partner_share;
    /** @type {string} */
    phone;
    /** @type {import("models").ResRole[]} */
    roleIds = this.computedShallowEqual(() => {
        // Note: user.role_ids is a RecordList, but flatMap only flattens
        // standard arrays; hence the explicit conversion with Array.from.
        const roles = this.user_ids?.flatMap((user) => Array.from(user.role_ids)) ?? [];
        roles.sort((r1, r2) => r1.sequence - r2.sequence || r1.id - r2.id);
        return roles;
    });
    /** @type {string} */
    tz;
    /** @type {import("luxon").DateTime} */
    offline_since = this.computed(() => {
        const dts = this.user_ids.map((u) => u.offline_since).filter((dt) => dt);
        return dts.length ? DateTime.max(...dts) : undefined;
    });
    user_ids = fields.Many("res.users", { inverse: "partner_id" });
    write_date = fields.Datetime();

    get avatarUrl() {
        const accessTokenParam = {};
        if (this.store.self_user?.share !== false) {
            accessTokenParam.access_token = this.avatar_128_access_token;
        }
        return imageUrl("res.partner", this.id, "avatar_128", {
            ...accessTokenParam,
            unique: this.write_date,
        });
    }

    /**
     * ⚠️ This is intentionally a getter and not a field!
     *
     * If this becomes a compute field, any other compute field that reads `displayName`
     * while iterating several records (e.g. `visibleCards` on `discuss.channel`, which
     * sorts call members by `member.persona?.displayName`) would be marked for recompute
     * every time `displayName` is read, which in turn re triggers `displayName`'s compute
     * for the next record. Recompute chain can exceed the call stack size. This
     * computation is simple enough that it doesn't need a compute anyway.
     */
    get displayName() {
        return this.name || this.display_name;
    }

    /** The cleaned email to display, falling back to the raw email when there is no normalized form. */
    get displayEmail() {
        return this.email_normalized || this.email;
    }

    searchChat() {
        return this.store["discuss.channel"].records
            .values()
            .find(
                (channel) =>
                    channel.channel_type === "chat" && channel.correspondent?.partner_id?.eq(this)
            );
    }

    get isBot() {
        return this.eq(this.store.odoobot);
    }

    statusSubtitle() {
        return this.statusSubtitleParts()
            .map((part) => part.text)
            .join(" · ");
    }

    statusSubtitleParts() {
        const statusMessage = this.main_user_id?.status_message;
        return statusMessage ? [{ class: "text-muted", text: statusMessage }] : [];
    }
}

ResPartner.register();
