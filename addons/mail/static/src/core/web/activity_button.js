import { ActivityListPopover } from "@mail/core/web/activity_list_popover";

import { Component, signal, types, useProps } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { Record } from "@web/model/relational_model/record";

const ACTIVITY_STATE_COLORS = {
    overdue: "danger",
    today: "warning",
    planned: "success",
};

export class ActivityButton extends Component {
    static template = "mail.ActivityButton";

    buttonRef = signal.ref();
    isOpen = signal(false);

    setup() {
        super.setup();
        this.props = useProps({
            record: types.instanceOf(Record),
            buttonClasses: types.string().optional(),
        });
        this.popover = usePopover(ActivityListPopover, {
            position: "bottom-start",
            onClose: () => this.isOpen.set(false),
        });
        this.defaultActivityDecorationClass = "btn-light";
    }

    get btnContextualClass() {
        const { activity_state, activity_exception_decoration } = this.props.record.data;
        const color = activity_exception_decoration || ACTIVITY_STATE_COLORS[activity_state];
        return color ? `o_status o_status_${color}` : this.defaultActivityDecorationClass;
    }

    get buttonIcon() {
        const { activity_ids, activity_type_icon } = this.props.record.data;
        if (activity_ids.records.length) {
            return activity_type_icon || "checklist";
        } else {
            return "schedule";
        }
    }

    getMostUrgentActivityCount() {
        const { activity_ids, activity_state } = this.props.record.data;
        const mostUrgentActivities = activity_ids.records.filter(
            (activity) => activity.data.state === activity_state
        );
        return mostUrgentActivities.length;
    }

    /** Number of activities in a less urgent state than the most urgent one. */
    getOtherActivityCount() {
        return this.props.record.data.activity_ids.count - this.getMostUrgentActivityCount();
    }

    get title() {
        if (this.props.record.data.activity_exception_decoration) {
            return _t("Warning");
        }
        const { activity_summary, activity_type_id } = this.props.record.data;
        const name = activity_summary || activity_type_id?.display_name;
        if (!name) {
            return _t("Show activities");
        }
        const otherCount = this.props.record.data.activity_ids.count - 1;
        if (otherCount > 0) {
            return _t("%(name)s and %(count)s more", { name, count: otherCount });
        }
        return name;
    }

    async onClick() {
        if (this.popover.isOpen()) {
            this.popover.close();
        } else {
            const resId = this.props.record.resId;
            const selectedRecords = this.props.record.model.root?.selection ?? [];
            const selectedIds = selectedRecords.map((r) => r.resId);
            // If the current record is not selected, ignore the selection
            const resIds =
                selectedIds.includes(resId) && selectedIds.length > 1 ? selectedIds : undefined;
            this.popover.open(this.buttonRef(), {
                activityIds: this.props.record.data.activity_ids.currentIds,
                onActivityChanged: (thread) => {
                    const recordToLoad = resIds ? selectedRecords : [this.props.record];
                    recordToLoad.forEach((r) => r.load());
                    this.onActivityChanged();
                    this.popover.close();
                },
                resId,
                resIds,
                resModel: this.props.record.resModel,
            });
            this.isOpen.set(true);
        }
    }

    /** Add custom behavior on activity changed */
    onActivityChanged() {}
}
