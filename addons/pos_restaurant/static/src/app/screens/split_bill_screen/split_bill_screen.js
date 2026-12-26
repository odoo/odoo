import { SplitBillScreen } from "@point_of_sale/app/screens/split_bill_screen/split_bill_screen";
import { patch } from "@web/core/utils/patch";

patch(SplitBillScreen.prototype, {
    setup() {
        super.setup(...arguments);
        this.isTransferred = false;
    },

    _getOrderName(order) {
        return order.table_id?.table_number.toString() || super._getOrderName(order);
    },

    _prepareSplitLineValues(line, split) {
        const values = super._prepareSplitLineValues(...arguments);
        if (!this.pos.config.module_pos_restaurant) {
            return values;
        }
        let newCourse;
        const course = line.course_id;
        if (course) {
            split.newCourses ??= new Map();
            newCourse = split.newCourses.get(course.index);
            if (!newCourse) {
                newCourse = this.pos.models["restaurant.order.course"].create({
                    order_id: split.newOrder,
                    index: course.index,
                    name: course.name,
                    course_id: course.course_id,
                    fired: course.fired,
                    fired_date: course.fired_date,
                });
                split.newCourses.set(course.index, newCourse);
            }
        }
        return { ...values, course_id: newCourse?.id };
    },

    async _applySplitPricing(originalOrder, newOrder) {
        return super._applySplitPricing(originalOrder, this.isTransferred ? null : newOrder);
    },

    async _beforeSplitOrderSync(split) {
        await super._beforeSplitOrderSync(...arguments);
        if (this.pos.config.module_pos_restaurant) {
            const { originalOrder } = split;
            originalOrder.setCustomerCount(originalOrder.getCustomerCount() - 1);
        }
    },

    async transferSplittedOrder(event) {
        // Prevents triggering the 'startTransferOrder' event listener
        event.stopPropagation();
        if (this.isPartialSelection) {
            this.isTransferred = true;
            await this.createSplittedOrder();
        }
        this.pos.startTransferOrder();
    },
});
