import { fields, Record } from "@mail/model/export";

export class DiscussCategory extends Record {
    static _name = "discuss.category";

    setup() {
        super.setup(...arguments);
        this.onChange(
            () => [this.busChannel],
            function subscribeToBusChannel(busChannel) {
                if (busChannel) {
                    this.store.bus.addChannel(busChannel);
                    return () => this.store.bus.deleteChannel(busChannel);
                }
            }
        );
    }

    /** @type {string} */
    bus_channel_access_token;
    get busChannel() {
        const channel = `discuss.category_${this.id}`;
        return this.bus_channel_access_token
            ? `${channel}_${this.bus_channel_access_token}`
            : channel;
    }
    channel_ids = fields.Many("discuss.channel");
    /** @type {number} */
    id;
    /** @type {string} */
    name;
    /** @type {number} */
    sequence;
}

DiscussCategory.register();
