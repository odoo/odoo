import { Store } from "@mail/../tests/mock_server/store";
import { fields, getKwArgs, makeKwArgs, webModels } from "@web/../tests/web_test_helpers";
import { isEmail } from "@web/core/utils/strings";

/** @typedef {import("@web/../tests/web_test_helpers").ModelRecord} ModelRecord */

export class ResPartner extends webModels.ResPartner {
    _inherit = ["mail.thread"];

    complete_name = fields.Char({ compute: "_compute_complete_name" });
    description = fields.Char({ string: "Description" });
    hasWriteAccess = fields.Boolean({ default: true });
    message_main_attachment_id = fields.Many2one({
        relation: "ir.attachment",
        string: "Main attachment",
    });
    is_in_call = fields.Boolean({ compute: "_compute_is_in_call" });
    email_normalized = fields.Char({ compute: "_compute_email_normalized" });
    tz = fields.Char();

    _views = {
        form: /* xml */ `
            <form>
                <sheet>
                    <field name="name"/>
                </sheet>
                <chatter/>
            </form>`,
    };

    _compute_complete_name() {
        // mock: res.partner.complete_name is computed from name in Python; default to it here so
        // domains that search complete_name (e.g. voip get_contacts) match, while keeping any value
        // a test sets explicitly.
        for (const partner of this) {
            partner.complete_name ||= partner.name;
        }
    }

    _compute_is_in_call() {
        /** @type {import("mock_models").DiscussChannelMember} */
        const DiscussChannelMember = this.env["discuss.channel.member"];
        for (const partner of this) {
            const memberIds = DiscussChannelMember.search([["partner_id", "=", partner.id]]);
            partner.is_in_call =
                this.env["discuss.channel.rtc.session"].search([
                    ["channel_member_id", "in", memberIds],
                ]).length > 0;
        }
    }

    _compute_email_normalized() {
        for (const partner of this) {
            // Mirror tools.email_normalize: keep only the address part, lowercased.
            const match = (partner.email || "").match(/<([^<>]+)>\s*$/);
            const address = (match ? match[1] : partner.email || "").trim();
            partner.email_normalized = address.includes("@") ? address.toLowerCase() : false;
        }
    }

    /**
     * @param {string} [search]
     * @param {number} [limit]
     */
    get_mention_suggestions(search, limit = 8) {
        const kwargs = getKwArgs(arguments, "search", "limit");
        search = kwargs.search || "";
        limit = kwargs.limit || 8;

        /** @type {import("mock_models").ResUsers} */
        const ResUsers = this.env["res.users"];
        /** @type {import("mock_models").ResRole} */
        const ResRole = this.env["res.role"];

        search = search.toLowerCase();
        /**
         * Returns the given list of partners after filtering it according to
         * the logic of the Python method `get_mention_suggestions` for the
         * given search term. The result is truncated to the given limit and
         * formatted as expected by the original method.
         *
         * @param {ModelRecord[]} partners
         * @param {string} search
         * @param {number} limit
         */
        const mentionSuggestionsFilter = (partners, search, limit) => {
            const matchingPartnerIds = partners
                .filter((partner) => {
                    // no search term is considered as return all
                    if (!search) {
                        return true;
                    }
                    // otherwise name or email must match search term
                    if (partner.name && partner.name.toLowerCase().includes(search)) {
                        return true;
                    }
                    if (partner.email && partner.email.toLowerCase().includes(search)) {
                        return true;
                    }
                    return false;
                })
                .map((partner) => partner.id);
            // reduce results to max limit
            matchingPartnerIds.length = Math.min(matchingPartnerIds.length, limit);
            return matchingPartnerIds;
        };

        // add main suggestions based on users
        const partnersFromUsers = ResUsers._filter([])
            .map((user) => this.browse(user.partner_id)[0])
            .filter((partner) => partner);
        const mainMatchingPartnerIds = mentionSuggestionsFilter(partnersFromUsers, search, limit);

        let extraMatchingPartnerIds = [];
        // if not enough results add extra suggestions based on partners
        const remainingLimit = limit - mainMatchingPartnerIds.length;
        if (mainMatchingPartnerIds.length < limit) {
            const partners = this._filter([["id", "not in", mainMatchingPartnerIds]]);
            extraMatchingPartnerIds = mentionSuggestionsFilter(partners, search, remainingLimit);
        }

        const store = new Store().add(
            this.browse(mainMatchingPartnerIds.concat(extraMatchingPartnerIds)),
            (res) => {
                res.from_method("_store_partner_fields");
                res.from_method("_store_mention_fields");
            }
        );
        const roleIds = ResRole.search(
            [["name", "ilike", search || ""]],
            makeKwArgs({ limit: limit || 8 })
        );
        store.add(ResRole.browse(roleIds), ["name", "user_ids_count"]);

        return store.as_dict();
    }

    /**
     * @param {number} [channel_id]
     * @param {string} [search]
     * @param {number} [limit]
     */
    get_mention_suggestions_from_channel(channel_id, search, limit = 8) {
        const kwargs = getKwArgs(arguments, "channel_id", "search", "limit");
        channel_id = kwargs.channel_id;
        search = kwargs.search || "";
        limit = kwargs.limit || 8;

        /** @type {import("mock_models").DiscussChannelMember} */
        const DiscussChannelMember = this.env["discuss.channel.member"];
        /** @type {import("mock_models").ResUsers} */
        const ResUsers = this.env["res.users"];
        /** @type {import("mock_models").ResRole} */
        const ResRole = this.env["res.role"];
        /** @type {import("mock_models").DiscussChannel} */
        const channel = this.env["discuss.channel"].browse(channel_id)[0];
        const searchLower = search.toLowerCase();

        const extraDomain = [
            ["user_ids", "!=", false],
            ["active", "=", true],
            ["partner_share", "=", false],
        ];
        const parent_channel = this.browse(channel.parent_channel_id);
        const allowed_group = parent_channel?.group_public_id ?? channel.group_public_id;
        if (allowed_group) {
            extraDomain.push(["group_ids", "in", allowed_group]);
        }
        const baseDomain = search
            ? ["|", ["name", "ilike", searchLower], ["email", "ilike", searchLower]]
            : [];
        const partners = this._search_mention_suggestions(
            baseDomain,
            limit,
            channel_id,
            extraDomain
        );
        const store = new Store();
        const memberIds = DiscussChannelMember.search([
            ["channel_id", "in", [channel.id, channel.parent_channel_id]],
            ["partner_id", "in", partners],
        ]);
        const users = ResUsers.search([["partner_id", "in", partners]]).reduce((map, userId) => {
            const [user] = ResUsers.browse(userId);
            map[user.partner_id] = user;
            return map;
        }, {});
        store.add(DiscussChannelMember.browse(memberIds), "_store_identifying_fields");
        store.add(this.browse(partners), (res) => {
            res.from_method("_store_partner_fields");
            res.from_method("_store_mention_fields");
        });
        for (const partnerId of partners) {
            const data = {
                name: users[partnerId]?.name,
                group_ids: users[partnerId]?.group_ids.includes(allowed_group)
                    ? allowed_group
                    : undefined,
            };
            store.add(this.browse(partnerId), data);
        }
        const roleIds = ResRole.search(
            [["name", "ilike", searchLower || ""]],
            makeKwArgs({ limit: limit || 8 })
        );
        store.add(ResRole.browse(roleIds), ["name", "user_ids_count"]);
        return store.as_dict();
    }

    /* override */
    _compute_display_name() {
        super._compute_display_name();
        for (const record of this) {
            if (record.parent_id && !record.name) {
                const [parent] = this.env["res.partner"].browse(record.parent_id);
                const type = this._fields.type.selection.find((item) => item[0] === record.type);
                record.display_name = `${parent.name}, ${type[1]}`;
            }
        }
    }

    /**
     * @param {Array} domain
     * @param {number} limit
     * @param {number} channel_id
     * @param {Array} extraDomain
     * @returns {Array}
     */
    _search_mention_suggestions(domain, limit, channel_id, extraDomain) {
        const DiscussChannelMember = this.env["discuss.channel.member"];
        const ResUsers = this.env["res.users"];

        const channel = this.env["discuss.channel"].browse(channel_id)[0];
        const memberPartnerIds = DiscussChannelMember.search([
            ["channel_id", "in", [channel.id, channel.parent_channel_id]],
        ]).map((memberId) => DiscussChannelMember.browse(memberId)[0].partner_id);
        let partnerIds = [];
        if (!domain?.length && channel) {
            partnerIds = memberPartnerIds;
        } else {
            partnerIds = ResUsers.search(domain).map(
                (userId) => ResUsers.browse(userId)[0].partner_id
            );
            partnerIds.push(
                ...this.search([
                    ["id", "in", memberPartnerIds],
                    ["user_ids", "=", false],
                    ...domain,
                ])
            );
        }
        if (extraDomain?.length) {
            const usersWithAccess = ResUsers.search(extraDomain).map(
                (userId) => ResUsers.browse(userId)[0].partner_id
            );
            partnerIds.push(...usersWithAccess);
        }
        return Array.from(new Set(partnerIds)).slice(0, limit);
    }

    _store_avatar_fields(res) {
        res.attr("avatar_128_access_token", (p) => p.id); // mock: token is the record id
        res.attr("write_date");
    }

    _store_im_status_fields(res) {
        res.many("user_ids", "_store_im_status_fields", { sudo: true });
    }

    _store_mention_fields(res) {
        res.attr("mention_token", (p) => p.id); // mock simplification
    }

    _store_avatar_card_fields(res) {
        res.extend(["name", "partner_share"]);
        this._store_avatar_fields(res);
        res.from_method("_store_im_status_fields", { internal: true });
        this._compute_main_user_id(); // compute not automatically triggering when necessary
        res.one("main_user_id", "_store_avatar_card_fields", { sudo: true });
        if (res.is_for_internal_users()) {
            res.extend(["email_normalized", "phone", "tz"]);
            res.attr("email", undefined, { predicate: (p) => !p.email_normalized });
        }
    }

    _store_channel_invite_fields(res, { channel } = {}) {
        this._store_partner_fields(res);
    }

    _store_partner_fields(res) {
        res.extend(["active", "is_company", "name", "partner_share"]);
        this._store_avatar_fields(res);
        res.from_method("_store_im_status_fields", { internal: true });
        this._compute_main_user_id(); // compute not automatically triggering when necessary
        res.one("main_user_id", "_store_main_user_fields", { sudo: true });
        res.extend(["email_normalized", "tz"], { internal: true });
        res.attr("email", undefined, { predicate: (p) => !p.email_normalized, internal: true });
    }

    /**
     * @param {string} [search_term]
     * @param {number} [channel_id]
     * @param {number} [limit]
     */
    search_for_channel_invite(search_term, channel_id, limit = 30) {
        const kwargs = getKwArgs(arguments, "search_term", "channel_id", "limit");
        const store = new Store();
        const channel_invites = this._search_for_channel_invite(
            store,
            kwargs.search_term,
            kwargs.channel_id,
            kwargs.limit
        );
        let selectable_email = null;
        if (!channel_invites.partner_ids.length && isEmail(kwargs.search_term)) {
            const [channel] = this.env["discuss.channel"].browse(kwargs.channel_id);
            if (
                ["chat", "group"].includes(channel?.channel_type) ||
                (channel?.channel_type === "channel" && !channel.group_public_id)
            ) {
                selectable_email = kwargs.search_term;
            }
        }
        return { store_data: store.as_dict(), ...channel_invites, selectable_email };
    }

    /**
     * @param {string} [search_term]
     * @param {number} [channel_id]
     * @param {number} [limit]
     */
    _search_for_channel_invite(store, search_term, channel_id, limit = 30) {
        const kwargs = getKwArgs(arguments, "store", "search_term", "channel_id", "limit");
        search_term = kwargs.search_term || "";
        channel_id = kwargs.channel_id;
        limit = kwargs.limit || 30;

        /** @type {import("mock_models").DiscussChannelMember} */
        const DiscussChannelMember = this.env["discuss.channel.member"];
        /** @type {import("mock_models").ResUsers} */
        const ResUsers = this.env["res.users"];

        search_term = search_term.toLowerCase(); // simulates ILIKE
        let memberPartnerIds;
        if (channel_id) {
            memberPartnerIds = new Set(
                DiscussChannelMember._filter([["channel_id", "=", channel_id]]).map(
                    (member) => member.partner_id
                )
            );
        }
        // simulates domain with relational parts (not supported by mock server)
        const matchingPartnersIds = ResUsers._filter([])
            .filter((user) => {
                const [partner] = this.browse(user.partner_id);
                // user must have a partner
                if (!partner) {
                    return false;
                }
                // not current partner
                if (!channel_id && partner.id === this.env.user.partner_id) {
                    return false;
                }
                // user should not already be a member of the channel
                if (channel_id && memberPartnerIds.has(partner.id)) {
                    return false;
                }
                // no name is considered as return all
                if (!search_term) {
                    return true;
                }
                if (partner.name && partner.name.toLowerCase().includes(search_term)) {
                    return true;
                }
                return false;
            })
            .map((user) => user.partner_id)
            .reduce((ids, partnerId) => {
                if (!ids.includes(partnerId)) {
                    ids.push(partnerId);
                }
                return ids;
            }, []);
        const count = matchingPartnersIds.length;
        matchingPartnersIds.length = Math.min(count, limit);
        this._search_for_channel_invite_to_store(matchingPartnersIds, store, channel_id);
        return {
            count,
            partner_ids: matchingPartnersIds,
        };
    }

    _search_for_channel_invite_to_store(ids, store, channel_id) {
        store.add(this.browse(ids), "_store_channel_invite_fields");
    }

    /**
     * @param {number} id
     * @returns {number}
     */
    _get_needaction_count(id) {
        /** @type {import("mock_models").MailNotification} */
        const MailNotification = this.env["mail.notification"];

        const [partner] = this.browse(id);
        return MailNotification._filter([
            ["res_partner_id", "=", partner.id],
            ["read_date", "=", false],
        ]).length;
    }

    _get_current_persona() {
        /** @type {import("mock_models").MailGuest} */
        const MailGuest = this.env["mail.guest"];
        /** @type {import("mock_models").ResUsers} */
        const ResUsers = this.env["res.users"];

        if (ResUsers._is_public(this.env.uid)) {
            return [null, MailGuest._get_guest_from_context()];
        }
        return [this.browse(this.env.user.partner_id)[0], null];
    }
}
