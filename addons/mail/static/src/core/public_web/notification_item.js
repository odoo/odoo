import { DiscussAvatar } from "@mail/core/common/discuss_avatar";
import { useHover } from "@mail/utils/common/hooks";
import { useAncestors } from "@mail/core/common/ancestor_plugin";

import { Component, signal, t, usePlugin, useProps } from "@odoo/owl";

import { ActionSwiper, onSwipeType } from "@web/core/action_swiper/action_swiper";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { useService } from "@web/core/utils/hooks";

const { DateTime } = luxon;

const isMarkAsRead = t.boolean();
const isMiddleClick = t.boolean();

export class NotificationItem extends Component {
    static components = { ActionSwiper, DiscussAvatar };
    static template = "mail.NotificationItem";

    markAsReadRef = signal.ref();

    setup() {
        super.setup();
        this.ancestors = useAncestors({ inNotificationItem: true });
        this.DateTime = DateTime;
        this.ui = usePlugin(UIPlugin);
        this.store = useService("mail.store");
        this.props = useProps({
            className: t.string().optional(""),
            counter: t.number().optional(0),
            datetime: t.instanceOf(DateTime).optional(),
            hasMarkAsReadButton: t.boolean().optional(),
            iconSrc: t.string().optional(),
            important: t.or([t.boolean(), t.number()]).optional(),
            isActive: t.boolean().optional(),
            muted: t.number().optional(0),
            onClick: t.function([isMarkAsRead, isMiddleClick.optional()]),
            onSwipeLeft: onSwipeType.optional(),
            onSwipeRight: onSwipeType.optional(),
            persona: t
                .or([
                    t.instanceOf(this.store["res.partner"]),
                    t.instanceOf(this.store["mail.guest"]),
                ])
                .optional(),
            rootRef: t.signal(t.instanceOf(HTMLElement)).optional(() => signal.ref()),
            slots: t.object().optional(),
            textClassName: t.string().optional(""),
            thread: t.instanceOf(this.store["mail.thread"]).optional(),
        });
        this.rootRef = this.props.rootRef;
        this.rootHover = useHover(this.rootRef);
    }

    get dateText() {
        if (!this.props.datetime) {
            return "";
        }
        const startOfToday = this.store.startOfToday;
        if (this.props.datetime.hasSame(startOfToday, "day")) {
            return this.props.datetime.toLocaleString(DateTime.TIME_SIMPLE);
        }
        if (this.props.datetime.hasSame(startOfToday, "year")) {
            return this.props.datetime?.toLocaleString({ month: "short", day: "numeric" });
        }
        return this.props.datetime?.toLocaleString(DateTime.DATE_MED);
    }

    get attClass() {
        return {
            "o-important": this.props.important,
            "o-interest": this.props.muted === 0,
            "opacity-50": this.props.muted === 2,
<<<<<<< 5edfcde6225b26bdd330a15b7d01d9fa84307085
            "px-1 py-2 gap-1 o-small": this.ui.isSmall(),
            "o-px-1_5 py-1 o-gap-1_5": !this.ui.isSmall(),
||||||| 36ade4b2b4e7af8d47f3a285f39943404b6a339f
            "px-1 py-2 gap-1 o-small": this.ui.isSmall,
            "o-px-1_5 py-1 gap-2": !this.ui.isSmall,
=======
            "px-1 py-2 gap-1 o-small": this.ui.isSmall,
            "o-px-1_5 py-2 gap-2": !this.ui.isSmall,
>>>>>>> 582a6438f4c323b9e2f1539b1084db11dd56ebbb
            "o-active": this.props.isActive,
            [this.props.className]: this.props.className,
        };
    }

    onClick(ev, isMiddleClick) {
        this.props.onClick(this.markAsReadRef()?.contains(ev.target), isMiddleClick);
    }
}
