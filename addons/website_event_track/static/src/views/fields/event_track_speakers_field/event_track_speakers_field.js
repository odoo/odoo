import { Component, t, useProps } from "@odoo/owl";
import { usePopover } from "@web/core/popover/popover_hook";
import { registry } from "@web/core/registry";
import { TagsList } from "@web/core/tags_list/tags_list";
import {
    CardMany2ManyTagsAvatarUserField,
    cardMany2ManyTagsAvatarUserField,
} from "@mail/views/web/fields/many2many_avatar_user_field/many2many_avatar_user_field";

export class EventTrackSpeakersPopover extends Component {
    static template = "website_event_track.EventTrackSpeakersPopover";
    props = useProps({
        tags: t.array(t.object()),
        close: t.function(),
    });
}

/**
 * Show the names of all the speakers in a popover when clicking on the "+X"
 * counter, instead of displaying all the avatars on the card.
 */
export class EventTrackSpeakersTagsList extends TagsList {
    static template = "website_event_track.EventTrackSpeakersTagsList";

    setup() {
        super.setup();
        this.popover = usePopover(EventTrackSpeakersPopover);
    }

    get visibleTagCount() {
        // only the first speaker on the card, the others are behind the counter
        return Math.min(this.props.tags.length, 1);
    }

    togglePopover(ev) {
        if (this.popover.isOpen()) {
            this.popover.close();
        } else {
            this.popover.open(ev.currentTarget, { tags: this.props.tags });
        }
    }
}

export class EventTrackSpeakersField extends CardMany2ManyTagsAvatarUserField {
    static components = {
        ...CardMany2ManyTagsAvatarUserField.components,
        TagsList: EventTrackSpeakersTagsList,
    };
}

registry.category("fields").add("event_track_speakers", {
    ...cardMany2ManyTagsAvatarUserField,
    component: EventTrackSpeakersField,
});
