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
import { getOrderChanges } from "@point_of_sale/app/models/utils/order_change";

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
                this.models["pos.order"].find((o) => o.state === "draft" && o.isDirectSale) ||
                this.addNewOrder()
            );
        }
        return super.openOrder;
    },
    get defaultPage() {
        if (this.config.module_pos_restaurant && this.config.default_screen === "tables") {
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
                const value = this.env.utils.formatCurrency(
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
            categoryCount = this.getCategoryCount(order);
        }
        const result = await super.sendOrderInPreparation(order, opts);

        if (result && this.config.module_pos_restaurant && categoryCount.length) {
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
            await this.setCustomerCount(order, removeEmptyOrder);
            if (order.getCustomerCount() === 0 && order.table_id) {
                order.setCustomerCount(order.table_id.seats);
            }
            order.uiState.guestSetted = true;
        }
    },
    async sendOrderInPreparationUpdateLastChange(order, opts = {}) {
        if (!opts.cancelled) {
            order.cleanCourses();
            const firstCourse = order.getFirstCourse();
            if (firstCourse && !firstCourse.fired) {
                firstCourse.fired = true;
                order.deselectCourse();
            }
        }

        return await super.sendOrderInPreparationUpdateLastChange(order, opts);
    },
    handlePreparationHistory(srcPrep, destPrep, srcLine, destLine, qty) {
        const srcKey = srcLine.preparationKey;
        const destKey = destLine.preparationKey;
        const srcQty = srcPrep[srcKey]?.quantity;
        const existingDestQty = destPrep[destKey]?.quantity || 0;

        if (srcQty) {
            if (srcQty <= qty) {
                const newPrep = {
                    ...srcPrep[srcKey],
                    uuid: destLine.uuid,
                    quantity: existingDestQty + srcQty,
                };
                destPrep[destKey] = newPrep;
                delete srcPrep[srcKey];
            } else {
                srcPrep[srcKey].quantity = srcQty - qty;
                destPrep[destKey] = {
                    ...srcPrep[srcKey],
                    uuid: destLine.uuid,
                    quantity: existingDestQty + qty,
                };
            }
        }
    },
    async _mergeLines(orphanLine, destinationLine, destOrder, sourceOrder, mergedCourses) {
        let uuid;
        if (destinationLine) {
            destinationLine.merge(orphanLine);
            uuid = destinationLine.uuid;
            this.handlePreparationHistory(
                sourceOrder.last_order_preparation_change.lines,
                destOrder.last_order_preparation_change.lines,
                orphanLine,
                destinationLine,
                orphanLine.qty
            );
        } else {
            const serializedLine = { ...orphanLine.raw };
            serializedLine.order_id = destOrder.id;
            delete serializedLine.uuid;
            delete serializedLine.id;
            const newLine = this.models["pos.order.line"].create(serializedLine, false, true);
            newLine.course_id = orphanLine.course_id?.id;
            uuid = newLine.uuid;
            this.handlePreparationHistory(
                sourceOrder.last_order_preparation_change.lines,
                destOrder.last_order_preparation_change.lines,
                orphanLine,
                newLine,
                orphanLine.qty
            );
        }
        if (orphanLine.course_id && mergedCourses) {
            // Replace the line uuid in the merged courses, also when merged into an existing line
            const course = mergedCourses[orphanLine.course_id.uuid];
            if (course?.lines) {
                course.lines = course.lines.map((lineUuid) =>
                    lineUuid === orphanLine.uuid ? uuid : lineUuid
                );
            }
        }
        return uuid;
    },
    getLinesToMerge(sourceOrder, destinationOrder) {
        return sourceOrder.lines;
    },
    _assignCoursesToOrderLines(order, affectedLines) {
        for (const line of affectedLines) {
            const { course } = this.autoCourseAllocation(line.product_id) || {};
            if (course) {
                line.course_id = course;
            }
        }
    },
    breakCombo(orderline) {
        if (!this.isSelectedLineCombo || !this.config.use_course_allocation) {
            return super.breakCombo(...arguments);
        }
        const order = this.selectedOrder;
        const comboLines = orderline.combo_line_ids;
        const result = super.breakCombo(...arguments);

        this._assignCoursesToOrderLines(order, comboLines);
        order.cleanCourses();

        return result;
    },
    autoCourseAllocation(product) {
        const config = this.config;
        if (!config.module_pos_restaurant || !config.use_course_allocation) {
            return null;
        }

        const order = this.getOrder();

        const categories = product.pos_categ_ids
            .map((c) => c.id)
            .includes(this.selectedCategory?.id)
            ? [this.selectedCategory]
            : product.pos_categ_ids;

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
    cleanAutoCourseAllocation(result, allocation) {
        if (!result && allocation?.isNew) {
            allocation.course.delete();
        }
    },
    async _mergeOrders(sourceOrder, destOrder) {
        const mergedCourses = this.mergeCourses(sourceOrder, destOrder);

        const sourceLastPrint = sourceOrder.lastPrints.at(-1);

        // Sum the guest counts from both orders
        const totalGuests = sourceOrder.getCustomerCount() + destOrder.getCustomerCount();
        destOrder.setCustomerCount(totalGuests);

        const sourceLines = this.getLinesToMerge(sourceOrder, destOrder);
        for (const orphanLine of sourceLines) {
            const destinationLine = destOrder?.lines?.find((l) => l.canBeMergedWith(orphanLine));
            const uuid = await this._mergeLines(
                orphanLine,
                destinationLine,
                destOrder,
                sourceOrder,
                mergedCourses
            );

            if (sourceOrder.table_id) {
                destOrder.uiState.unmerge[uuid] = {
                    table_id: sourceOrder.table_id.id,
                    quantity: orphanLine.qty,
                };
            }

            orphanLine.delete();
        }
        if (sourceOrder.pricelist_id?.id !== destOrder.pricelist_id?.id) {
            destOrder.setPricelist(destOrder.pricelist_id);
        }
        if (mergedCourses) {
            destOrder.uiState.unmergeCourses = {
                ...destOrder.uiState.unmergeCourses,
                ...mergedCourses,
            };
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
        const destLastPrint = destOrder.lastPrints.at(-1);
        const combinedPrint = {
            new: [...(destLastPrint?.new || []), ...(sourceLastPrint?.new || [])],
            cancelled: [...(destLastPrint?.cancelled || []), ...(sourceLastPrint?.cancelled || [])],
            noteUpdate: [
                ...(destLastPrint?.noteUpdate || []),
                ...(sourceLastPrint?.noteUpdate || []),
            ],
        };
        if (destLastPrint?.internal_note || sourceLastPrint?.internal_note) {
            combinedPrint.internal_note =
                destLastPrint?.internal_note || sourceLastPrint?.internal_note;
        }
        if (destLastPrint?.general_customer_note || sourceLastPrint?.general_customer_note) {
            combinedPrint.general_customer_note =
                destLastPrint?.general_customer_note || sourceLastPrint?.general_customer_note;
        }
        if (
            combinedPrint.new.length ||
            combinedPrint.cancelled.length ||
            combinedPrint.noteUpdate.length ||
            combinedPrint.internal_note ||
            combinedPrint.general_customer_note
        ) {
            destOrder.pushLastPrints(combinedPrint);
        }
    },
    async mergeOrders(sourceOrder, destOrder) {
        await this._mergeOrders(sourceOrder, destOrder);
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
        const getCourseKey = (course) =>
            course.course_id ? `course_${course.course_id.id}` : `index_${course.index}`;
        const courseMap = new Map();
        sourceOrder.course_ids.forEach((course) => {
            courseMap.set(getCourseKey(course), course);
            result[course.uuid] = {
                table_id: sourceOrder.table_id?.id,
                lines: course.line_ids.map((l) => l.uuid),
                index: course.index,
                name: course.name,
                course_id: course.course_id?.id,
                fired: course.fired,
                fired_date: course.fired_date,
            };
        });

        // Add courses from the target, merging lines if the courses match
        destOrder.course_ids?.forEach((targetCourse) => {
            const key = getCourseKey(targetCourse);
            if (courseMap.has(key)) {
                // If the course already exists, merge the lines
                const sourceCourse = courseMap.get(key);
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
            courseMap.set(key, targetCourse);
        });

        // Ensures all courses are assigned to the target order
        const mergedCourses = Array.from(courseMap.values()).sort((a, b) => a.index - b.index);
        mergedCourses.forEach((course) => (course.order_id = destOrder.id));
        destOrder.course_ids = mergedCourses;
        return result;
    },
    async syncRestoredOrders(order, newOrder) {
        await this.syncAllOrders({ orders: [order, newOrder] });
    },
    async restoreOrdersToOriginalTable(order, unmergeTable) {
        if (!order?.uiState?.unmerge) {
            return false;
        }

        const beforeMergeDetails = Object.entries(order.uiState.unmerge).reduce(
            (acc, [uuid, details]) => {
                if (details.table_id === unmergeTable.id) {
                    acc.push({
                        quantity: details.quantity,
                        uuid: uuid,
                    });
                }
                return acc;
            },
            []
        );
        let beforeMergeCourseDetails;
        if (order?.uiState?.unmergeCourses) {
            beforeMergeCourseDetails = Object.entries(order.uiState.unmergeCourses).reduce(
                (acc, [uuid, details]) => {
                    if (details.table_id === unmergeTable.id) {
                        acc.push({
                            ...details,
                            uuid: uuid,
                        });
                    }
                    return acc;
                },
                []
            );
        }

        if (beforeMergeDetails.length) {
            const newOrder = this.addNewOrder({ table_id: unmergeTable });

            const courseByLines = {};
            if (beforeMergeCourseDetails?.length) {
                // Restore courses
                for (const courseDetails of beforeMergeCourseDetails) {
                    const course = this.data.models["restaurant.order.course"].create({
                        order_id: newOrder,
                        index: courseDetails.index,
                        fired: courseDetails.fired,
                        fired_date: courseDetails.fired_date,
                        course_id: courseDetails.course_id || false,
                        name: courseDetails.name || _t("Course ") + courseDetails.index,
                    });
                    courseDetails.lines?.forEach((lineUuid) => {
                        courseByLines[lineUuid] = course;
                    });
                    delete order.uiState.unmergeCourses[courseDetails.uuid];
                }
            }

            for (const detail of beforeMergeDetails) {
                const line = order.lines.find((l) => l.uuid === detail.uuid);
                const serializedLine = { ...line.raw };
                delete serializedLine.uuid;
                delete serializedLine.id;
                const course = courseByLines[detail.uuid];
                Object.assign(serializedLine, {
                    order_id: newOrder.id,
                    qty: detail.quantity,
                    course_id: false, // never keep the course of the merged order
                });

                const newLine = this.models["pos.order.line"].create(serializedLine, false, true);
                if (course) {
                    newLine.course_id = course;
                }
                if (parseFloat(line.qty - detail.quantity) === 0) {
                    line.delete();
                } else {
                    line.setQuantity(line.qty - newLine.qty);
                }
                this.handlePreparationHistory(
                    order.last_order_preparation_change.lines,
                    newOrder.last_order_preparation_change.lines,
                    line,
                    newLine,
                    detail.quantity
                );

                delete order.uiState.unmerge[line.uuid];
            }
            // Drop the courses emptied by the unmerge
            order.cleanCourses();
            newOrder.cleanCourses();
            await this.syncRestoredOrders(order, newOrder);
            return newOrder;
        }

        return false;
    },
    removeOrder(order) {
        const orderRemoved = super.removeOrder(...arguments);
        if (this.removeOrderShouldRedirect(order, orderRemoved)) {
            this.navigate("FloorScreen");
        }
        return orderRemoved;
    },
    removeOrderShouldRedirect(order, hasBeenRemoved) {
        const wasCurrentOrder = this.selectedOrderUuid === order?.uuid;
        return (
            hasBeenRemoved &&
            wasCurrentOrder &&
            this.config.module_pos_restaurant &&
            this.router.state.current !== "TicketScreen"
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
                    const quantityChange = this.getOrderChanges(order);
                    acc.changed += quantityChange.count;
                    return acc;
                },
                { changed: 0 }
            );
            table.uiState.orderCount = tableOrders.length;
            table.uiState.changeCount = qtyChange.changed;
        }
    },
    get categoryCount() {
        return this.getCategoryCount();
    },
    getCategoryCount(order = this.getOrder()) {
        const orderChanges = this.getOrderChanges(order);
        const linesChanges = orderChanges.orderlines;

        const categories = Object.values(linesChanges)
            .filter((l) => !l.isCombo)
            .reduce((acc, curr) => {
                const categories =
                    this.models["product.product"].get(curr.product_id)?.product_tmpl_id
                        ?.pos_categ_ids || [];

                for (const category of categories.slice(0, 1)) {
                    if (!acc[category.id]) {
                        acc[category.id] = {
                            count: curr.quantity,
                            name: category.name,
                        };
                    } else {
                        acc[category.id].count += curr.quantity;
                    }
                }

                return acc;
            }, {});
        const noteCount = ["general_customer_note", "internal_note"].reduce(
            (count, note) => count + (note in orderChanges ? 1 : 0),
            0
        );

        const nbNoteChange = Object.keys(orderChanges.noteUpdate).length;
        if (nbNoteChange) {
            categories["noteUpdate"] = { count: nbNoteChange, name: _t("Note") };
        }
        // Only send modeUpdate if there's already an older mode in progress.
        if (
            orderChanges.modeUpdate &&
            Object.keys(order.last_order_preparation_change.lines).length
        ) {
            const displayName = _t(order.preset_id?.name);
            categories["modeUpdate"] = { count: 1, name: displayName };
        }

        return [
            ...Object.values(categories),
            ...(noteCount > 0 ? [{ count: noteCount, name: _t("Message") }] : []),
        ];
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
        if (this.config.module_pos_restaurant && this.router.state.current === "ProductScreen") {
            const orderUuid = this.router.state.params.orderUuid;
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
            this.router.state.current === "ProductScreen" &&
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
    createOrderIfNeeded(data) {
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
        let currentCourse;
        if (this.config.module_pos_restaurant) {
            const order = this.getOrder();
            this.addPendingOrder([order.id]);
            if (!order.uiState.booked) {
                order.setBooked(true);
            }
            if (order.hasCourses()) {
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

        if (currentCourse && result?.combo_line_ids) {
            result.combo_line_ids.forEach((line) => {
                line.course_id = currentCourse;
            });
        }

        return result;
    },
    async submitOrder() {
        const order = this.getOrder();
        await this.ensureGuestCustomerCount(order);
        this.sendOrderInPreparationUpdateLastChange(order);
        this.showDefault();
    },
    async reprintOrder() {
        const order = this.getOrder();
        await this.sendOrderInPreparation(order, { explicitReprint: true });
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
            if (this.router.state.current === "FloorScreen") {
                const tableElement = ev.target.closest(".table");
                if (!tableElement) {
                    return;
                }

                try {
                    this.ui.block();
                    this.isOrderTransferMode = false;
                    const table = this.getTableFromElement(tableElement);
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
            } else if (this.router.state.current === "TicketScreen") {
                const orderElement = ev.target.closest(".order-row");
                if (!orderElement) {
                    return;
                }

                try {
                    this.ui.block();
                    this.isOrderTransferMode = false;
                    const order = this.getOrderFromElement(orderElement);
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
    async prepareOrderTransfer(order, destinationTable) {
        const originalTable = order.table_id;
        this.alert.dismiss();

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
            if (!(await this.prepareOrderTransfer(sourceOrder, destinationTable))) {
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
    async mergeTableOrders(orderUuid, destinationTable) {
        const sourceOrder = this.models["pos.order"].getBy("uuid", orderUuid);

        if (!(await this.prepareOrderTransfer(sourceOrder, destinationTable))) {
            await this.syncAllOrders({ orders: [sourceOrder] });
            return;
        }

        const destinationOrder = this.getActiveOrdersOnTable(destinationTable.rootTable)[0];
        await this.mergeOrders(sourceOrder, destinationOrder);
        await this.setTable(destinationTable);
        return destinationOrder;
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
            // Assign order lines to the first course
            order.lines.forEach((line) => (line.course_id = course));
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
        return course;
    },
    async fireCourse(course) {
        const order = course.order_id;
        course.fired = true;
        order.deselectCourse();
        await this.checkPreparationStateAndSentOrderInPreparation(order, {
            cancelled: false,
            firedCourseId: course.id,
            byPassPrint: true,
        });
        await this.printCourseTicket(course);
        return true;
    },
    async printCourseTicket(course) {
        try {
            const changes = {
                new: [],
                cancelled: [],
                noteUpdate: course.lines.map((line) => ({ product_id: line.getProduct().id })),
                noteUpdateTitle: `${course.name} ${_t("fired")}`,
                printNoteUpdateData: false,
            };
            await this.ticketPrinter.printOrderChanges({
                order: this.getOrder(),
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
            const mainLine = selectedLine.combo_parent_id || selectedLine;
            lines.push(mainLine);
            if (mainLine.combo_line_ids?.length) {
                lines.push(...mainLine.combo_line_ids);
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
            const changes = getOrderChanges(order, this.config.preparationCategories);
            changeCount += changes.nbrOfChanges;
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

    get showEditPlanButton() {
        return true;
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
