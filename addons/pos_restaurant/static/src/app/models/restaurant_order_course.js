import { registry } from "@web/core/registry";
import { Base } from "@point_of_sale/app/models/related_models";
import { formatDuration } from "@pos_restaurant/app/utils/time";

export class RestaurantOrderCourse extends Base {
    static pythonModel = "restaurant.order.course";

    isSelected() {
        return this.order_id?.uiState.selected_course_uuid === this.uuid;
    }
    get lines() {
        return this.line_ids;
    }
    isEmpty() {
        return this.line_ids?.length === 0;
    }
    isReadyToFire() {
        return !this.fired && !this.isEmpty();
    }

    get latestFiredCourse() {
        return this.order_id?.firedCourses.at(-1);
    }

    getDuration() {
        if (!this.fired_date) {
            return false;
        }

        const firedCourses = this.order_id.firedCourses;
        const next = firedCourses[firedCourses.indexOf(this) + 1];
        return formatDuration(this.fired_date, next?.fired_date);
    }
}

registry
    .category("pos_available_models")
    .add(RestaurantOrderCourse.pythonModel, RestaurantOrderCourse);
