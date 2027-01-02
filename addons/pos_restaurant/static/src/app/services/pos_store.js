import { patch } from "@web/core/utils/patch";
import { CONSOLE_COLOR, PosStore } from "@point_of_sale/app/services/pos_store";
import { ConnectionLostError } from "@web/core/network/rpc";
import { _t } from "@web/core/l10n/translation";
import { formatList } from "@web/core/l10n/utils/format_list";
import { EditOrderNamePopup } from "@pos_restaurant/app/components/popup/edit_order_name_popup/edit_order_name_popup";
import { NumberPopup } from "@point_of_sale/app/components/popups/number_popup/number_popup";
import { SelectionPopup } from "@point_of_sale/app/components/popups/selection_popup/selection_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { logPosMessage } from "@point_of_sale/app/utils/pretty_console_log";
import { isSamePosDevice } from "@point_of_sale/app/utils/devices_synchronisation";

patch(PosStore.prototype, {
    /**
     * @override
     */
    async setup() {
        this.tableSyncing = false;
        this.tableSelectorState = false;
        await super.setup(...arguments);
    },
    get firstPage() {
        const screen = super.firstPage;

        if (!this.config.module_pos_restaurant) {
            return screen;
        }

        return screen.page === "LoginScreen"
            ? { page: "LoginScreen", params: {} }
            : this.defaultPage;
    },
    get openOrder() {
        if (this.config.module_pos_restaurant) {
            return (
                this.models["pos.order"].find(
                    (o) =>
                        o.state === "draft" &&
                        (o.isDirectSale || (this.floorPlan?.isEmpty() && o.isEmptyOrder()))
                ) || this.addNewOrder()
            );
        }
        return super.openOrder;
    },
    navigate(routeName) {
        if (routeName === "FloorScreen" && this.floorPlan?.isEmpty()) {
            return this.showDefault();
        }
        return super.navigate(...arguments);
    },
    get defaultPage() {
        if (
            this.config.module_pos_restaurant &&
            this.config.default_screen === "tables" &&
            !this.floorPlan?.isEmpty()
        ) {
            return {
                page: "FloorScreen",
                params: {},
            };
        }
        return super.defaultPage;
    },
    saveIfOrder() {
        if (!this.config.module_pos_restaurant) {
            return super.saveIfOrder(...arguments);
        }
        const currentOrder = this.getOrder();
        if (currentOrder) {
            this.addPendingOrder([currentOrder.id]);
        }
        this.syncAllOrders();
        return true;
    },
    createNewOrder() {
        const order = super.createNewOrder(...arguments);

        if (this.floorPlan?.isEmpty() && order.isDirectSaleCandidate) {
            order.floating_order_name = order.tracking_number;
        }

        if (order.table_id) {
            order.setCustomerCount(order.table_id.seats);
        }

        return order;
    },
    shouldSelectPreset(order) {
        return order.isDirectSale && this.config.available_preset_ids.length > 1;
    },
    async preSyncAllOrders(orders) {
        if (this.config.module_pos_restaurant) {
            for (const order of orders) {
                // Avoid to block others devices on register screen when no table and name is set.
                if (!order.table_id && !order.floating_order_name) {
                    order.floating_order_name = order.floatingOrderName || order.pos_reference;
                }
            }
        }
        return super.preSyncAllOrders(...arguments);
    },
    async postSyncAllOrders(orders) {
        await super.postSyncAllOrders(...arguments);
        // The server merges an order synced on a table into the open order of that table,
        // the local order is left empty (its lines are moved) and must be removed
        for (const order of orders.filter((o) => o.table_id && !o.finalized)) {
            const mergedOrders = this.models["pos.order"].filter(
                (o) => !o.isSynced && o.table_id?.id === order.table_id.id && !o.lines.length
            );
            for (const mergedOrder of mergedOrders) {
                if (this.getOrder()?.uuid === mergedOrder.uuid) {
                    this.setOrder(order);
                }
                this.removeOrder(mergedOrder, false); // Not synced so no need server delete
            }
        }
    },
    async setCustomerCount(o = false, removeEmptyOrder = true) {
        const currentOrder = o || this.getOrder();
        const count = await makeAwaitable(this.dialog, NumberPopup, {
            startingValue: currentOrder.customer_count,
            feedback: (buffer) => {
                const value = this.formatCurrency(
                    currentOrder?.amountPerGuest(parseInt(buffer, 10) || 0) || 0
                );
                return value ? `${value} / ${_t("Guest")}` : "";
            },
        });
        const guestCount = parseInt(count, 10) || currentOrder.customer_count;
        if (guestCount == 0 && currentOrder.lines.length === 0) {
            if (removeEmptyOrder) {
                this.removeOrder(currentOrder);
                this.navigate("FloorScreen");
            }
            return false;
        }
        currentOrder.setCustomerCount(guestCount);
        this.addPendingOrder([currentOrder.id]);
        return true;
    },
    async sendOrderInPreparation(order, opts = {}) {
        let categoryCount = [];
        if (!opts.cancelled && opts?.showNotification) {
            categoryCount = order.preparationChanges.categoryCount;
        }
        const result = await super.sendOrderInPreparation(order, opts);

        if (this.config.module_pos_restaurant && categoryCount.length) {
            const categorySummary = formatList(
                categoryCount.map((cat) => `${cat.count} ${cat.name}`)
            );
            this.notification.add(_t("%s, sent to the kitchen", categorySummary), {
                type: "success",
            });
        }
        return result;
    },
    async ensureGuestCustomerCount(order, removeEmptyOrder = true) {
        const currentPreset = order.preset_id;
        if (
            !order.finalized &&
            this.config.module_pos_restaurant &&
            !order.isRefund &&
            this.config.use_presets &&
            currentPreset?.use_guest &&
            !order.uiState.guestSetted
        ) {
            const previousCount = order.getCustomerCount();
            await this.setCustomerCount(order, removeEmptyOrder);
            if (order.getCustomerCount() === 0 && order.table_id) {
                order.setCustomerCount(order.table_id.seats);
            }
            const delta = order.getCustomerCount() - previousCount;
            const originalOrder = order.originalSplittedOrder;
            if (delta && originalOrder && !originalOrder.finalized) {
                originalOrder.setCustomerCount(originalOrder.getCustomerCount() - delta);
                this.addPendingOrder([originalOrder.id]);
            }
            order.uiState.guestSetted = true;
        }
    },
    async sendOrderInPreparationUpdateLastChange(order, opts = {}) {
        const send = () => super.sendOrderInPreparationUpdateLastChange(order, opts);
        if (!opts.cancelled) {
            order.cleanCourses();
            const firstCourse = order.getFirstCourse();
            if (firstCourse && !firstCourse.fired) {
                this.markCourseFired(firstCourse);
                order.deselectCourse();
                return await this.unfireCourseOnError(firstCourse, send);
            }
        }
        return await send();
    },
    handlePreparationOrder(destOrder, prepOrders) {
        for (const prepOrder of prepOrders) {
            prepOrder.pos_order_id = destOrder;
        }
    },
    handlePreparationLine(destLine, prepLines) {
        for (const prepLine of prepLines) {
            prepLine.pos_order_line_id = destLine;
        }
    },
    _assignCoursesToOrderLines(order, affectedLines) {
        for (const line of affectedLines) {
            const { course } = this.autoCourseAllocation(line.product_id.product_tmpl_id) || {};
            if (course) {
                line.course_id = course;
            }
        }
    },
    breakCombo(orderline) {
        if (!this.isSelectedLineCombo || !this.config.use_course_allocation) {
            return super.breakCombo(...arguments);
        }
        const order = this.getOrder();
        const comboLines = orderline.combo_line_ids;
        const result = super.breakCombo(...arguments);

        this._assignCoursesToOrderLines(order, comboLines);
        order.cleanCourses();

        return result;
    },
    async mergeOrders(sourceOrder, destOrder) {
        let whileGuard = 0;
        // The merged order takes the destination's preset, so the source's fee lines
        // are stale: drop them, the recompute below re-applies the fee on the merged
        // base. A refund order keeps its own (see recomputeServiceFees).
        if (!sourceOrder.isRefund && !destOrder.isRefund) {
            sourceOrder.removeAllServiceFeeLines();
        }
        const mergedCourses = this.mergeCourses(sourceOrder, destOrder);
        // Sum the guest counts from both orders
        const totalGuests = sourceOrder.getCustomerCount() + destOrder.getCustomerCount();
        destOrder.setCustomerCount(totalGuests);

        const prepOrders = this.models["pos.prep.order"].filter(
            (l) => l.pos_order_id?.uuid === sourceOrder.uuid
        );
        this.handlePreparationOrder(destOrder, prepOrders);
        while (sourceOrder.lines.length) {
            const orphanLine = sourceOrder.lines[0];
            const destinationLine = destOrder?.lines?.find((l) => l.canBeMergedWith(orphanLine));
            let uuid = "";
            const prepLines = orphanLine.prep_line_ids;
            if (destinationLine) {
                destinationLine.merge(orphanLine);
                uuid = destinationLine.uuid;
                this.handlePreparationLine(destinationLine, prepLines);
            } else {
                const serializedLine = { ...orphanLine.raw };
                serializedLine.order_id = destOrder.id;
                delete serializedLine.uuid;
                delete serializedLine.id;
                const newLine = this.models["pos.order.line"].create(serializedLine, false, true);
                newLine.course_id = orphanLine.course_id?.id;
                uuid = newLine.uuid;
                if (orphanLine.course_id && mergedCourses) {
                    // Replace new line uuid in the merged courses
                    const course = mergedCourses[orphanLine.course_id.uuid];
                    if (course?.lines) {
                        course.lines = course.lines.map((lineUuid) =>
                            lineUuid === orphanLine.uuid ? uuid : lineUuid
                        );
                    }
                }
                this.handlePreparationLine(newLine, prepLines);
            }

            orphanLine.delete();
            whileGuard++;
            if (whileGuard > 1000) {
                break;
            }
        }
        if (sourceOrder.pricelist_id?.id !== destOrder.pricelist_id?.id) {
            destOrder.setPricelist(destOrder.pricelist_id);
        }
        if (destOrder.courses) {
            // Ensure unassigned lines in destOrder are linked to the last course
            const lastCourse = destOrder.courses?.at(-1);
            if (lastCourse) {
                destOrder.lines.forEach((line) => {
                    if (!line.course_id) {
                        line.course_id = lastCourse;
                    }
                });
            }
        }
        // Re-apply the fee on the merged base before syncing. The courses are only
        // settled above, so the fee can be pinned to the last one.
        destOrder.recomputeServiceFees();
        if (typeof destOrder.id === "number") {
            await this.syncAllOrders({ orders: [destOrder] });
        }
        await this.deleteOrders([sourceOrder], [], typeof sourceOrder.id === "number");
        return destOrder;
    },
    mergeCourses(sourceOrder, destOrder) {
        if (!sourceOrder.hasCourses() && !destOrder?.hasCourses()) {
            return;
        }
        const result = {}; // Contains the required info to restore merge courses in the original table
        const courseMap = new Map();
        sourceOrder.course_ids.forEach((course) => {
            courseMap.set(course.index, course);
            result[course.uuid] = {
                table_id: sourceOrder.table_id?.id,
                lines: course.line_ids.map((l) => l.uuid),
                index: course.index,
                fired: course.fired,
                fired_date: course.fired_date,
            };
        });

        // Add courses from the target, merging lines if course numbers match
        destOrder.course_ids?.forEach((targetCourse) => {
            if (courseMap.has(targetCourse.index)) {
                // If the course already exists, merge the lines
                const sourceCourse = courseMap.get(targetCourse.index);
                if (sourceCourse) {
                    const sourceCourseLines = [...sourceCourse.line_ids];
                    sourceCourseLines.forEach((source_line) => {
                        source_line.course_id = targetCourse;
                        source_line.combo_line_ids?.forEach((line) => {
                            line.course_id = targetCourse;
                        });
                    });
                    result[targetCourse.uuid] = result[sourceCourse.uuid];
                    delete result[sourceCourse.uuid];
                }
            }
            courseMap.set(targetCourse.index, targetCourse);
        });

        // Ensures all courses are assigned to the target order
        const mergedCourses = Array.from(courseMap.values()).sort((a, b) => a.index - b.index);
        mergedCourses.forEach((course) => (course.order_id = destOrder.id));
        destOrder.course_ids = mergedCourses;
        return result;
    },
    removeOrder(order) {
        const orderRemoved = super.removeOrder(...arguments);
        if (this.removeOrderShouldRedirect(order, orderRemoved)) {
            this.navigate("FloorScreen");
        }
        return orderRemoved;
    },
    onDeleteOrderConfirmed(order) {
        super.onDeleteOrderConfirmed(...arguments);
        // Don't wait for the preparation tickets to be printed to navigate to floor screen (like when sending to the kitchen)
        if (
            this.config.module_pos_restaurant &&
            this.selectedOrderUuid === order.uuid &&
            this.router.currentScreen() === "ProductScreen"
        ) {
            this.navigate("FloorScreen");
            if (!this.floorPlan?.isEmpty()) {
                this.setOrder(null);
            }
        }
    },
    removeOrderShouldRedirect(order, hasBeenRemoved) {
        const wasCurrentOrder = this.selectedOrderUuid === order?.uuid;
        return (
            hasBeenRemoved &&
            wasCurrentOrder &&
            this.config.module_pos_restaurant &&
            this.router.currentScreen() !== "TicketScreen"
        );
    },
    async closingSessionNotification(data) {
        await super.closingSessionNotification(...arguments);
        this.computeTableCount(data);
    },
    computeTableCount(data) {
        const tableIds = data?.table_ids;
        const tables = tableIds
            ? this.models["restaurant.table"].readMany(tableIds)
            : this.models["restaurant.table"].getAll();
        const orders = this.getOpenOrders();
        for (const table of tables) {
            const tableOrders = orders.filter(
                (order) => order.table_id?.id === table.id && !order.finalized
            );
            const qtyChange = tableOrders.reduce(
                (acc, order) => {
                    const quantityChange = order.preparationChanges;
                    acc.changed += quantityChange.quantity;
                    return acc;
                },
                { changed: 0 }
            );
            table.uiState.orderCount = tableOrders.length;
            table.uiState.changeCount = qtyChange.changed;
        }
    },
    canEditPayment(order) {
        return order.isTippedAfterPayment ? false : super.canEditPayment(order);
    },
    get selectedTable() {
        return this.getOrder()?.table_id;
    },
    showDefault() {
        const page = this.defaultPage;
        this.navigate(page.page, page.params);
    },
    async handleUrlParams(event) {
        await super.handleUrlParams(...arguments);
        if (this.config.module_pos_restaurant && this.router.currentScreen() === "ProductScreen") {
            const orderUuid = this.router.currentScreenParams().orderUuid;
            const order = this.models["pos.order"].getBy("uuid", orderUuid);
            if (order && order.table_id) {
                this.setTable(order.table_id);
            }
        }
    },
    //@override
    async afterProcessServerData() {
        const data = await super.afterProcessServerData(...arguments);
        this.restoreSampleDataState();
        if (this.config.module_pos_restaurant) {
            this.initFloorPlan();
        }
        return data;
    },
    //@override
    addNewOrder(data = {}) {
        if (
            this.config.module_pos_restaurant &&
            this.router.currentScreen() === "ProductScreen" &&
            !data.table_id &&
            !data.is_refund &&
            this.getOrder()?.finalized &&
            this.selectedTable
        ) {
            // When a table isn't synchronized and paid from another device
            // clicking on a table will re-create a direct sales.
            // But the user might not be aware of this and expects the table
            // to be linked to the new order.
            data = { ...data, table_id: this.selectedTable };
        }
        const order = super.addNewOrder(data);
        if (this.config.module_pos_restaurant) {
            this.addPendingOrder([order.id]);
        }
        return order;
    },
    createOrderIfNeeded(data = {}) {
        if (this.config.module_pos_restaurant && !data["table_id"]) {
            let order = this.models["pos.order"].find(
                (order) => order.isDirectSale && !order.isSynced
            );
            if (!order) {
                order = this.createNewOrder(data);
            }
            return order;
        }
        return super.createOrderIfNeeded(...arguments);
    },
    async setTipOnOrder(order, tip, type = "fixed", value = false) {
        const line = await super.setTipOnOrder(order, tip, type, value);
        if (line && !line.course_id && order.hasCourses()) {
            line.course_id = order.getSelectedCourse() ?? order.getLastCourse();
        }
        return line;
    },
    async addLineToCurrentOrder(vals, opts = {}, configure = true) {
        if (typeof vals.product_tmpl_id === "number") {
            vals = {
                ...vals,
                product_tmpl_id: this.models["product.template"].get(vals.product_tmpl_id),
            };
        }
        let currentCourse;
        let autoAllocation = null;

        const isComboProduct = vals.product_tmpl_id.combo_ids?.length > 0;

        if (this.config.module_pos_restaurant) {
            const order = this.getOrder();
            this.addPendingOrder([order.id]);
            if (!order.uiState.booked) {
                order.setBooked(true);
            }

            if (this.config.use_course_allocation && vals.product_tmpl_id && !isComboProduct) {
                autoAllocation = this.autoCourseAllocation(vals.product_tmpl_id);
            }

            if (autoAllocation) {
                currentCourse = autoAllocation.course;
                vals = { ...vals, course_id: currentCourse };
            } else if (order.hasCourses()) {
                let course = order.getSelectedCourse();
                if (!course) {
                    course = order.getLastCourse();
                }
                currentCourse = course;
                order.selectCourse(course);
                vals = { ...vals, course_id: course };
            }
        }

        const result = await super.addLineToCurrentOrder(vals, opts, configure);

        if (!result && autoAllocation?.isNew) {
            autoAllocation.course.delete();
        }

        if (this.config.module_pos_restaurant && result && isComboProduct) {
            if (this.config.use_course_allocation) {
                let firstChildCourse = null;
                const parentAllocation = this.autoCourseAllocation(vals.product_tmpl_id);
                result.combo_line_ids.forEach((line) => {
                    const childTmpl = line.product_id.product_tmpl_id;
                    const childAllocation = this.autoCourseAllocation(childTmpl);
                    if (childAllocation) {
                        line.course_id = childAllocation.course;
                    } else {
                        line.course_id = parentAllocation ? parentAllocation.course : currentCourse;
                    }
                    if (!firstChildCourse) {
                        firstChildCourse = line.course_id;
                    }
                });
                if (isComboProduct && firstChildCourse) {
                    result.course_id = firstChildCourse;
                }
            } else if (currentCourse) {
                result.combo_line_ids.forEach((line) => {
                    line.course_id = currentCourse;
                });
            }
        }

        return result;
    },

    autoCourseAllocation(productTmpl) {
        const config = this.config;
        if (!config.module_pos_restaurant || !config.use_course_allocation) {
            return null;
        }

        const order = this.getOrder();
        const categories = productTmpl.pos_categ_ids
            .map((c) => c.id)
            .includes(this.selectedCategory?.id)
            ? [this.selectedCategory]
            : productTmpl.pos_categ_ids;

        const courseCandidate = categories
            .map((c) => c.course_id)
            .filter(Boolean)
            .sort((a, b) => a.sequence - b.sequence);

        if (courseCandidate.length === 0) {
            return null;
        }

        let isNew = false;
        let course = order.course_ids.find((c) => c.name === courseCandidate[0].name);
        if (!course) {
            isNew = true;
            course = this.addCourse({ backendCourse: courseCandidate[0] });
        }

        order.selectCourse(course);
        return { course, isNew };
    },
    async submitOrder() {
        const order = this.getOrder();
        await this.ensureGuestCustomerCount(order);
        this.showDefault();
        await this.sendOrderInPreparationUpdateLastChange(order);
        this.addPendingOrder([order.id]);
        if (order.isDirty()) {
            // showDefault() triggers unsetTable() which calls syncAllOrders(),
            // but sendOrderInPreparationUpdateLastChange holds the order in syncingOrders,
            // preventing that sync from picking it up. Sync only if still dirty after the lock
            // is released.
            await this.syncAllOrders({ orders: [order] });
        }
    },
    async reprintOrder() {
        const order = this.getOrder();
        await this.ticketPrinter.reprintOrderChanges({ order });
        this.showDefault();
    },
    async getServerOrders() {
        if (this.config.module_pos_restaurant) {
            const tableIds = [].concat(
                ...this.models["restaurant.floor"].map((floor) =>
                    floor.table_ids.map((table) => table.id)
                )
            );
            await this.syncAllOrders({ table_ids: tableIds });
        }
        //Need product details from backand to UI for urbanpiper
        return await super.getServerOrders();
    },
    getDefaultSearchDetails() {
        if (this.config.module_pos_restaurant) {
            return {
                fieldName: "REFERENCE",
                searchTerm: "",
            };
        }
        return super.getDefaultSearchDetails();
    },
    async openExistingOrder(order) {
        const isOpened = await super.openExistingOrder(...arguments);
        if (isOpened && this.config.module_pos_restaurant && order.table_id) {
            await this.setTable(order.getTable(), order.uuid);
        }
        return isOpened;
    },
    async setTable(table, orderUuid = null) {
        this.deviceSync.readDataFromServer();
        let currentOrder = table
            .getOrders()
            .find((order) => (orderUuid ? order.uuid === orderUuid : !order.finalized));

        if (currentOrder) {
            this.setOrder(currentOrder);
        } else {
            const potentialsOrders = this.models["pos.order"].filter(
                (o) =>
                    !o.table_id &&
                    !o.finalized &&
                    o.lines.length === 0 &&
                    !o.isSynced &&
                    !o.floating_order_name &&
                    !o.preset_time &&
                    (!o.preset_id || o.preset_id.id === this.config.default_preset_id?.id)
            );

            if (potentialsOrders.length) {
                currentOrder = potentialsOrders[0];
                currentOrder.update({ table_id: table });
                this.selectedOrderUuid = currentOrder.uuid;
            } else {
                this.addNewOrder({ table_id: table });
            }
        }
    },
    async editFloatingOrderName(order) {
        const payload = await makeAwaitable(this.dialog, EditOrderNamePopup, {
            title: _t("Set Order Name"),
            placeholder: _t("e.g. John"),
            startingValue: order.floatingOrderName,
            size: "sm",
        });
        if (payload) {
            if (order.isSynced) {
                this.data.write("pos.order", [order.id], {
                    floating_order_name: payload,
                });
            } else {
                order.floating_order_name = payload;
            }
        }
    },
    async handleSelectNamePreset(order) {
        if (this.config.module_pos_restaurant) {
            if (
                this.floorPlan?.isEmpty() &&
                !order.partner_id &&
                order.floating_order_name === order.tracking_number
            ) {
                return this.editFloatingOrderName(order);
            }
            const orderPreset = order.preset_id;
            if (orderPreset && !order.floating_order_name && !order.table_id) {
                order.floating_order_name = order.getPartner()?.name;
                if (!order.floating_order_name) {
                    await this.editFloatingOrderName(order);
                    //re-set the order in case an order was selected from the current orders list in the EditOrderNamePopup
                    order = this.getOrder();
                    if (!order.floating_order_name) {
                        return;
                    }
                }
            }
        } else {
            return super.handleSelectNamePreset(...arguments);
        }
    },
    findTable(tableNumber) {
        const find_table = (t) => t.table_number === parseInt(tableNumber);
        return (
            this.currentFloor?.table_ids.find(find_table) ||
            this.models["restaurant.table"].find(find_table)
        );
    },
    searchOrder(buffer) {
        const table = this.findTable(buffer);
        if (table) {
            this.setTableFromUi(table);
            return true;
        }
        return false;
    },
    async setTableFromUi(table, orderUuid = null) {
        if (this.isOrderSyncing(table.getOrder())) {
            return;
        }
        try {
            if (!orderUuid && this.getOrder()?.isFilledDirectSale) {
                this.transferOrder(this.getOrder().uuid, table);
                return;
            }
            this.tableSyncing = true;
            if (table.parent_id) {
                table = table.getParent();
            }
            await this.setTable(table, orderUuid);
        } catch (e) {
            if (!(e instanceof ConnectionLostError)) {
                throw e;
            }
            // Reject error in a separate stack to display the offline popup, but continue the flow
            Promise.reject(e);
        } finally {
            this.tableSyncing = false;
            const orders = this.getTableOrders(table.id);
            if (orders.length > 0) {
                this.setOrder(orders[0]);
                this.navigate(orders[0].getScreenData().name || "ProductScreen", {
                    orderUuid: orders[0].uuid,
                });
            } else {
                this.addNewOrder({ table_id: table });
                this.navigate("ProductScreen", {
                    orderUuid: this.getOrder().uuid,
                });
            }
            this.ensureGuestCustomerCount(this.getOrder(), false);
        }
    },
    getTableOrders(tableId) {
        const table = this.models["restaurant.table"].get(tableId);
        if (!table) {
            return [];
        }
        return table.getOrders();
    },
    async unsetTable() {
        const order = this.getOrder();
        if (order && !order.isBooked) {
            this.removeOrder(order);
        } else if (order) {
            if (order.isDirty()) {
                this.addPendingOrder([order.id]);
            }
            if (!this.isOrderTransferMode) {
                this.syncAllOrders();
            } else if (order && this.previousScreen !== "FeedbackScreen") {
                await this.syncAllOrders({ orders: [order] });
            }
        }
    },
    getActiveOrdersOnTable(table) {
        if (!table) {
            return [];
        }
        return table.getOrders().filter((o) => !o.finalized);
    },
    tableHasOrders(table) {
        return Boolean(table.getOrders().length);
    },
    getTableFromElement(el) {
        const tableId = el.dataset.table_id;
        return this.models["restaurant.table"].get(tableId);
    },
    getOrderFromElement(el) {
        const uuid = el.getAttribute("orderUuid");
        return this.models["pos.order"].getBy("uuid", uuid);
    },
    startTransferOrder() {
        this.isOrderTransferMode = true;
        const orderUuid = this.getOrder().uuid;
        const orderName = this.getOrder().getName();
        const closeNotification = this.notification.add(
            _t("You are currently transferring the order %s", orderName),
            {
                type: "warning",
                sticky: true,
                onClose: () => {
                    this.isOrderTransferMode = false;
                },
            }
        );
        const transferToItselfNotif = () => {
            closeNotification?.();
            this.notification.add(_t("You cannot transfer an order to itself"), {
                type: "danger",
            });
        };

        this.getOrder().setBooked(true);
        this.navigate("FloorScreen");
        const onClickWhileTransfer = async (ev) => {
            if (!this.isOrderTransferMode) {
                document.removeEventListener("click", onClickWhileTransfer);
                return;
            }

            // Transferring order to another order from FloorScreen
            if (this.router.currentScreen() === "FloorScreen") {
                if (ev.target.closest(".new-order")) {
                    try {
                        this.ui.block();
                        this.isOrderTransferMode = false;
                        await this.transferOrderToFloatingOrder(orderUuid);
                        this.navigate("ProductScreen", { orderUuid });
                        document.removeEventListener("click", onClickWhileTransfer);
                        closeNotification?.();
                    } finally {
                        this.ui.unblock();
                    }
                    return;
                }

                const tableElement = ev.target.closest(".table");
                if (!tableElement) {
                    return;
                }

                try {
                    this.ui.block();
                    const table = this.getTableFromElement(tableElement);
                    if (this.isOrderDeleting(table?.getOrder())) {
                        return;
                    }
                    this.isOrderTransferMode = false;
                    if (table) {
                        const order = table.getOrder();

                        if (order?.uuid === orderUuid) {
                            return transferToItselfNotif();
                        }

                        await this.transferOrder(orderUuid, table);
                        await this.setTableFromUi(table);
                        document.removeEventListener("click", onClickWhileTransfer);
                        closeNotification?.();
                    }
                } finally {
                    this.ui.unblock();
                }
            } else if (this.router.currentScreen() === "TicketScreen") {
                const orderElement = ev.target.closest(".order-row");
                if (!orderElement) {
                    return;
                }

                try {
                    this.ui.block();
                    const order = this.getOrderFromElement(orderElement);
                    if (this.isOrderDeleting(order)) {
                        return;
                    }
                    this.isOrderTransferMode = false;
                    if (order) {
                        if (order.uuid === orderUuid) {
                            return transferToItselfNotif();
                        }

                        await this.transferOrder(orderUuid, null, order);
                        this.setOrder(order);
                        this.navigate("ProductScreen", {
                            orderUuid: order.uuid,
                        });
                        document.removeEventListener("click", onClickWhileTransfer);
                        closeNotification?.();
                    }
                } finally {
                    this.ui.unblock();
                }
            }
        };
        document.addEventListener("click", onClickWhileTransfer);
    },
    prepareOrderTransfer(order, destinationTable) {
        const originalTable = order.table_id;
        this.alert.remove();

        if (destinationTable.rootTable.id === originalTable?.id) {
            this.setOrder(order);
            this.setTable(destinationTable);
            return false;
        }

        if (!this.tableHasOrders(destinationTable)) {
            order.table_id = destinationTable;
            this.setOrder(order);
            return false;
        }
        return true;
    },

    async transferOrder(orderUuid, destinationTable = null, destinationOrder = null) {
        if (!destinationTable && !destinationOrder) {
            return;
        }

        const sourceOrder = this.models["pos.order"].getBy("uuid", orderUuid);

        if (destinationTable) {
            if (!this.prepareOrderTransfer(sourceOrder, destinationTable)) {
                await this.syncAllOrders({ orders: [sourceOrder] });
                return;
            }
            destinationOrder = this.getActiveOrdersOnTable(destinationTable.rootTable)[0];
        }
        await this.mergeOrders(sourceOrder, destinationOrder, destinationTable);
        if (destinationTable) {
            await this.setTable(destinationTable);
        }
    },
    // Detach the order from its table so it becomes a floating order
    async transferOrderToFloatingOrder(orderUuid) {
        const order = this.models["pos.order"].getBy("uuid", orderUuid);
        order.table_id = false;
        if (!order.floating_order_name) {
            order.floating_order_name = order.floatingOrderName;
        }
        this.setOrder(order);
        await this.syncAllOrders({ orders: [order] });
    },
    async mergeTableOrders(orderUuid, destinationTable) {
        const sourceOrder = this.models["pos.order"].getBy("uuid", orderUuid);

        if (!this.prepareOrderTransfer(sourceOrder, destinationTable)) {
            await this.syncAllOrders({ orders: [sourceOrder] });
            return;
        }

        const destinationOrder = this.getActiveOrdersOnTable(destinationTable.rootTable)[0];
        await this.mergeOrders(sourceOrder, destinationOrder);
        await this.setTable(destinationTable);
    },
    getCustomerCount(tableId) {
        const tableOrders = this.getTableOrders(tableId).filter((order) => !order.finalized);
        return tableOrders.reduce((count, order) => count + order.getCustomerCount(), 0);
    },

    shouldCreatePendingOrder(order) {
        return (
            super.shouldCreatePendingOrder(order) ||
            order.course_ids?.length > 0 ||
            Boolean(order.table_id)
        );
    },
    setOrder(order) {
        if (order?.uuid !== this.selectedOrderUuid) {
            order?.ensureCourseSelection();
        }
        super.setOrder(order);
    },
    addCourse({ backendCourse } = {}) {
        const order = this.getOrder();
        const nextIdx = order.getNextCourseIndex();
        const course = this.data.models["restaurant.order.course"].create({
            order_id: order,
            index: nextIdx,
            course_id: backendCourse ? backendCourse : false,
            name: backendCourse ? backendCourse.name : _t("Course ") + nextIdx,
        });
        let selectedCourse = course;
        if (order.course_ids.length === 1 && order.lines.length > 0) {
            // Assign order lines to the first course, except the service fees:
            // they are pinned to the last course below.
            order.lines.forEach((line) => {
                if (!line.isServiceFeeLine()) {
                    line.course_id = course;
                }
            });
            // Create a second empty course
            if (!this.config.use_course_allocation) {
                selectedCourse = this.data.models["restaurant.order.course"].create({
                    order_id: order,
                    index: order.getNextCourseIndex(),
                    name: _t("Course ") + order.getNextCourseIndex(),
                });
            }
        }
        order.selectCourse(selectedCourse);
        // Keep the fee in the last course so it stays at the bottom of the order.
        order.serviceFeeLines.forEach((line) => (line.course_id = order.getLastCourse()));
        return course;
    },
    async unfireCourseOnError(course, send) {
        try {
            return await send();
        } catch (error) {
            course.fired = false;
            course.fired_date = undefined;
            throw error;
        }
    },
    markCourseFired(course) {
        course.fired = true;
        course.fired_date = luxon.DateTime.now();
    },
    async fireCourse(course) {
        const order = course.order_id;
        this.markCourseFired(course);
        order.deselectCourse();
        await this.printCourseTicket(course);
        return true;
    },
    async printCourseTicket(course) {
        try {
            const order = this.getOrder();
            const showItems = this.config.use_show_items_on_course_ticket;
            const changes = {
                quantity: 0,
                categoryCount: [],
                addedQuantity: [],
                removedQuantity: [],
                noteUpdate: course.line_ids.map(
                    (line) =>
                        order.dataMaker(line, line.getQuantity(), {
                            hideCourse: showItems,
                        }).data
                ),
                noteUpdateTitle: `${course.name} ${_t("fired")}`,
                printNoteUpdateData: showItems,
            };
            await this.ticketPrinter.printOrderChanges({
                order: order,
                opts: { orderChange: changes },
            });
        } catch (e) {
            logPosMessage("Store", "printCourseTicket", "Unable to print course", CONSOLE_COLOR, [
                e,
            ]);
        }
    },
    async transferLinesToCourse() {
        const order = this.getOrder();
        if (!order) {
            return;
        }
        const selectedLine = order.getSelectedOrderline();
        const selectedCourse = order.getSelectedCourse()
            ? order.getSelectedCourse()
            : selectedLine.course_id;
        const selectionList = this.getOrder().courses.map((course) => ({
            id: course.id,
            label: course.name,
            isSelected: course.id === selectedCourse?.id,
            item: course,
        }));
        const dialogTitle = selectedLine
            ? _t('Transfer "%s" to:', selectedLine.getFullProductName())
            : _t('Transfer all products of "%s" into:', selectedCourse.name);
        const destCourse = await makeAwaitable(this.dialog, SelectionPopup, {
            title: dialogTitle,
            list: selectionList,
        });
        if (!destCourse) {
            return;
        }
        const lines = [];
        if (selectedLine) {
            if (selectedLine.combo_parent_id) {
                lines.push(selectedLine);

                const parent = selectedLine.combo_parent_id;
                const otherSiblingsInSameCourse = parent.combo_line_ids.filter(
                    (child) =>
                        child.id !== selectedLine.id &&
                        child.course_id?.id === selectedLine.course_id?.id
                );
                if (
                    otherSiblingsInSameCourse.length === 0 &&
                    parent.course_id?.id === selectedLine.course_id?.id
                ) {
                    lines.push(parent);
                }
            } else {
                lines.push(selectedLine);
                if (selectedLine.combo_line_ids?.length) {
                    const sameCourseChildren = selectedLine.combo_line_ids.filter(
                        (child) => child.course_id?.id === selectedLine.course_id?.id
                    );
                    lines.push(...sameCourseChildren);
                }
            }
        } else {
            lines.push(...selectedCourse.lines);
        }
        lines.forEach((line) => {
            line.course_id = destCourse.id;
        });
        order.selectCourse(destCourse);
    },
    async loadSampleData() {
        if (this.config.module_pos_restaurant) {
            const data = { screen: "ProductScreen" };
            const table_number = this.getOrder()?.table_id?.table_number;
            if (table_number) {
                data.tableNumber = table_number;
            }
            sessionStorage.setItem("posPreSampleDataLoadState", JSON.stringify(data));
        }
        return super.loadSampleData();
    },
    restoreSampleDataState() {
        if (this.config.module_pos_restaurant) {
            let parsedState = sessionStorage.getItem("posPreSampleDataLoadState");
            if (!parsedState) {
                return;
            }
            try {
                sessionStorage.removeItem("posPreSampleDataLoadState");
                parsedState = JSON.parse(parsedState);
                const { tableNumber, screen } = parsedState;
                if (tableNumber) {
                    this.searchOrder(tableNumber);
                } else if (screen) {
                    this.showScreen(screen);
                }
            } catch (err) {
                logPosMessage(
                    "Store",
                    "restoreSampleDataState",
                    "Error while restoring sample data state",
                    CONSOLE_COLOR,
                    [err]
                );
            }
        }
    },
    setPartnerToCurrentOrder(partner) {
        super.setPartnerToCurrentOrder(partner);
        if (this.config.module_pos_restaurant) {
            this.addPendingOrder([this.getOrder().id]);
        }
    },
    getChangeCount(tableId) {
        // This information in uiState came by websocket
        // If the table is not synced, we need to count the unsynced orders
        let changeCount = 0;
        const tableOrders = this.models["pos.order"].filter(
            (o) => o.table_id?.id === tableId && !o.finalized
        );

        for (const order of tableOrders) {
            const changes = order.preparationChanges;
            changeCount += changes.quantity;
        }

        return { changes: changeCount };
    },

    initFloorPlan() {
        if (!this.config.module_pos_restaurant) {
            return;
        }
        this.floorPlan = this.env.services["pos_floor_plan"];
        this.floorPlan.init(this);
        this.data.connectWebSocket("FLOOR_PLAN_UPD", this.onFloorPlanUpdate.bind(this));
    },

    get currentFloor() {
        if (!this.floorPlan) {
            return null;
        }
        const floor = this.floorPlan.getSelectedFloor();
        return floor?.record;
    },

    set currentFloor(floor) {
        this.floorPlan?.selectFloorById(floor?.id);
    },

    get showSaveOrderButton() {
        return !this.getOrder().table_id && super.showSaveOrderButton;
    },

    async onFloorPlanUpdate(payload) {
        const { session_id, device_identifier } = payload;
        const isSameDevice = isSamePosDevice(session_id, device_identifier, this);
        logPosMessage(
            "Synchronisation",
            "FLOOR_PLAN_UPD",
            `Incoming synchronization from ${isSameDevice ? "this" : "another"} device`,
            CONSOLE_COLOR
        );

        if (isSameDevice) {
            return;
        }

        try {
            await this.floorPlan.refreshFloorPlan(true);
        } catch (e) {
            logPosMessage("Synchronisation", "FLOOR_PLAN_UPD", "Unable to sync", CONSOLE_COLOR, [
                e,
            ]);
        }
    },
});
