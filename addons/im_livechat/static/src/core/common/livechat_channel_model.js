import { Record } from "@mail/model/export";

export class LivechatChannel extends Record {
    static _name = "im_livechat.channel";

    /** @type {boolean} */
    are_you_inside;
    /** @type {number} */
    id;
    /** @type {string} */
    name;
    /** @type {string|false|undefined} */
    review_link;
}
LivechatChannel.register();
