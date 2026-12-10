import { fields } from "@mail/model/misc";
import { Record } from "@mail/model/record";

export class MailPollVote extends Record {
    static _name = "mail.poll.vote";

    /** @type {number} */
    id;
    guest_id = fields.One("mail.guest");
    option_id = fields.One("mail.poll.option", { inverse: "vote_ids" });
    persona = this.computed(() => this.user_id?.partner_id || this.guest_id);
    user_id = fields.One("res.users");
}
MailPollVote.register();
