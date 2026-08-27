import { Component, useProps, t } from "@odoo/owl";
import { useSelfOrder } from "@pos_self_order/app/services/self_order_service";
import { roundPrecision } from "@web/core/utils/numbers";

export class RewardCard extends Component {
    static template = "pos_self_order_loyalty.RewardCard";
    props = useProps({
        reward: t.object(),
        onClick: t.function().optional(() => () => {}),
        showPoints: t.boolean().optional(true),
        claimed: t.boolean().optional(false),
    });

    setup() {
        this.selfOrder = useSelfOrder();
    }

    pointToString(points) {
        points = roundPrecision(points, 0.01);
        return `${points} ${this.props.reward.program_id.portal_point_name}`;
    }

    get pointText() {
        return this.pointToString(this.props.reward.required_points);
    }

    /** The points the reward costs, shown until it's claimed. */
    get valueText() {
        return !this.props.claimed && this.props.showPoints && this.props.reward.required_points
            ? this.pointText
            : "";
    }

    get isLocked() {
        // Locked if the reward is not accessible by the user
        if (this.props.claimed) {
            return false;
        }
        return !this.selfOrder.currentOrder.availableRewards.some(
            (r) => r.reward.id === this.props.reward.id
        );
    }
}
