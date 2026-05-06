import { t } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import {
    ActionpadWidget,
    actionpadWidgetProps,
} from "@point_of_sale/app/screens/product_screen/action_pad/action_pad";
import { _t } from "@web/core/l10n/translation";
import { useTrackedAsync } from "@point_of_sale/app/hooks/hooks";

/**
 * @props partner
 */
Object.assign(actionpadWidgetProps, {
    setTable: t.function().optional(),
    assignOrder: t.function().optional(),
});

patch(ActionpadWidget.prototype, {
    setup() {
        super.setup();
        this.doSubmitOrder = useTrackedAsync(() => this.pos.submitOrder());
        this.doReprintOrder = useTrackedAsync(() => this.pos.reprintOrder());
    },
    get swapButton() {
        return (
            this.pos.config.module_pos_restaurant &&
            this.pos.router.currentScreen() !== "TicketScreen"
        );
    },
    get displayOrderButton() {
        const changes = this.currentOrder.preparationChanges;
        const noteChange = changes.noteChange;
        const categoryCount = changes.categoryCount.length > 0;
        return noteChange || categoryCount;
    },
    get categoryChanges() {
        const changes = this.currentOrder.preparationChanges;
        const categoryCount = [...changes.categoryCount];

        if (changes.noteChange) {
            categoryCount.unshift({ name: _t("Notes"), count: 1 });
        }

        return categoryCount;
    },
    hasQuantity(order) {
        if (!order) {
            return false;
        } else {
            return order.lines.reduce((totalQty, line) => totalQty + line.getQuantity(), 0) > 0;
        }
    },
    get highlightPay() {
        return (
            this.currentOrder?.lines?.length &&
            !this.displayOrderButton &&
            this.hasQuantity(this.currentOrder) &&
            !this.getCourseToFire()
        );
    },
    get displayFireCourseBtn() {
        const order = this.currentOrder;
        if (order.isDirectSale || !order.hasCourses()) {
            return false;
        }
        return this.getCourseToFire() != null;
    },
    get fireCourseBtnText() {
        const selectedCourse = this.getCourseToFire();
        if (selectedCourse) {
            return _t("Fire %s", selectedCourse.name);
        }
        return "";
    },
    getCourseToFire() {
        const course = this.currentOrder.getSelectedCourse();
        if (course?.isReadyToFire()) {
            return course;
        }
    },
    async clickFireCourse() {
        const course = this.getCourseToFire();
        if (!course) {
            return;
        }
        this.currentOrder.cleanCourses(); //remove empty course on fire course.
        await this.pos.unfireCourseOnError(course, () => this.pos.fireCourse(course));
        this.pos.showDefault();
    },
    get showAddCourse() {
        return (
            this.pos.config.module_pos_restaurant &&
            !this.currentOrder.isRefund &&
            !this.pos.config.use_course_allocation
        );
    },
    async clickNew() {
        await this.pos.syncAllOrders({ orders: [this.pos.getOrder()] });
        this.pos.showDefault();
    },
});
