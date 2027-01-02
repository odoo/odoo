import { Component, useProps, t, usePlugin } from "@odoo/owl";
import { IntervalPlugin } from "@point_of_sale/app/plugins/interval_plugin";
import { RestaurantOrderCourse } from "@pos_restaurant/app/models/restaurant_order_course";

export class OrderCourse extends Component {
    static template = "pos_restaurant.OrderCourse";
    props = useProps({
        course: t.instanceOf(RestaurantOrderCourse),
        course_index: t.number(),
        slots: t.object().optional(),
    });

    setup() {
        super.setup();
        this.interval = usePlugin(IntervalPlugin);
        this.duration = this.interval.watch(() => this.course.getDuration(), 60_000);
    }

    get course() {
        return this.props.course;
    }

    get isLive() {
        return this.course.latestFiredCourse?.uuid === this.course.uuid;
    }

    get comboSortedLines() {
        // Keep the service fees below the products, as PosOrder.getOrderlines does.
        const regularLines = [];
        const serviceFeeLines = [];
        for (const line of this.course.lines) {
            (line.isServiceFeeLine() ? serviceFeeLines : regularLines).push(line);
        }
        return [...regularLines, ...serviceFeeLines].reduce((acc, line) => {
            if (line.combo_line_ids?.length > 0) {
                acc.push(line);
                const childrenInCourse = line.combo_line_ids.filter(
                    (child) => child.course_id === line.course_id
                );
                acc.push(...childrenInCourse);
            } else if (!line.combo_parent_id) {
                acc.push(line);
            } else if (line.combo_parent_id && line.course_id !== line.combo_parent_id.course_id) {
                acc.push(line);
            }
            return acc;
        }, []);
    }

    clickCourse(evt, course) {
        const order = course.order_id;
        order.selectCourse(course);
    }
}
