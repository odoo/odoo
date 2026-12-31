import { describe, test, expect, advanceTime } from "@odoo/hoot";
import { click, waitFor, resize } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { contains, mountWithCleanup } from "@web/../tests/web_test_helpers";
import {
    setupPosEnv,
    getFilledOrder,
    setupAndMountPosApp,
} from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { ProductScreen } from "@point_of_sale/app/screens/product_screen/product_screen";
import { patch } from "@web/core/utils/patch";
import * as PosUiUtils from "@point_of_sale/../tests/unit/ui_utils";
import * as ResUiUtils from "@pos_restaurant/../tests/unit/ui_utils";
const Utils = { ...PosUiUtils, ...ResUiUtils };

definePosModels();

test.tags("desktop");
test("addProductToOrder", async () => {
    const store = await setupPosEnv();
    const models = store.models;
    const order = store.addNewOrder();

    order.config.use_course_allocation = true;

    const product1 = models["product.template"].get(5);
    const product2 = models["product.template"].get(6);
    const product3 = models["product.template"].get(12);
    const product4 = models["product.template"].get(19);

    const screen = await mountWithCleanup(ProductScreen, {
        props: {
            orderUuid: order.uuid,
        },
    });

    // Autoselect "Default Course 1"
    await screen.addProductToOrder(product1);
    const orderlines1 = order.getOrderlines();
    expect(orderlines1).toHaveLength(1);
    expect(order.courses).toHaveLength(1);
    expect(order.courses[0].name).toBe("Default Course 1");
    expect(orderlines1.filter((o) => o.course_id.id === order.courses[0].id)).toHaveLength(1);

    // Autoselect "Default Course 2"
    await screen.addProductToOrder(product2);
    const orderlines2 = order.getOrderlines();
    expect(orderlines2).toHaveLength(2);
    expect(order.courses).toHaveLength(2);
    expect(order.courses[1].name).toBe("Default Course 2");
    expect(orderlines2.filter((o) => o.course_id.id === order.courses[0].id)).toHaveLength(1);
    expect(orderlines2.filter((o) => o.course_id.id === order.courses[1].id)).toHaveLength(1);

    // No course related to the product category --> take the course selected
    await screen.addProductToOrder(product3);
    const orderlines3 = order.getOrderlines();
    expect(orderlines3).toHaveLength(3);
    expect(order.courses).toHaveLength(2);
    expect(orderlines3.filter((o) => o.course_id.id === order.courses[0].id)).toHaveLength(1);
    expect(orderlines3.filter((o) => o.course_id.id === order.courses[1].id)).toHaveLength(2);

    // Multicategory product --> take the course with the highest priority
    await screen.addProductToOrder(product4);
    const orderlines4 = order.getOrderlines();
    expect(orderlines4).toHaveLength(4);
    expect(orderlines4.filter((o) => o.course_id.id === order.courses[0].id)).toHaveLength(2);
    expect(orderlines4.filter((o) => o.course_id.id === order.courses[1].id)).toHaveLength(2);

    // Multicategory product with selected category --> take the course related to the selected category
    store.setSelectedCategory(2);
    await screen.addProductToOrder(product4);
    const orderlines5 = order.getOrderlines();
    expect(orderlines5).toHaveLength(5);
    expect(orderlines5.filter((o) => o.course_id.id === order.courses[0].id)).toHaveLength(2);
    expect(orderlines5.filter((o) => o.course_id.id === order.courses[1].id)).toHaveLength(3);

    // Multicategory product with selected category not related to the product --> take the course with the highest priority
    store.setSelectedCategory(4);
    await screen.addProductToOrder(product4);
    const orderlines6 = order.getOrderlines();
    expect(orderlines6).toHaveLength(5);
    expect(orderlines6.filter((o) => o.course_id.id === order.courses[0].id)).toHaveLength(2);
    expect(
        orderlines6
            .filter((o) => o.course_id.id === order.courses[0].id)
            .reduce((acc, o) => acc + o.qty, 0)
    ).toBe(3);
    expect(orderlines6.filter((o) => o.course_id.id === order.courses[1].id)).toHaveLength(3);
});

describe("Mobile Pay Button", () => {
    test.tags("mobile");
    test("Restaurant - Pay button with no preparation resource", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder();
        // Remove preparation resources (printers)
        store.models["pos.printer"].forEach((printer) => printer.delete());
        const screen = await mountWithCleanup(ProductScreen, {
            props: { orderUuid: order.uuid },
        });

        expect(Boolean(screen.swapButton)).toBe(false);
        await click("button:contains(In)");
        expect("button:contains('cart')").toHaveClass("btn-primary");
        expect(".pay-button:contains('Pay')").toHaveCount(1);
        expect(".pay-button:contains('Pay')").toHaveClass("btn-secondary");
        expect(".pay-button:contains('Pay')").toHaveAttribute("disabled");

        await contains(".product:contains('TEST')").click();
        expect(".pay-button:contains('Pay')").toHaveClass("btn-secondary");
        expect(".pay-button:contains('Pay')").not.toHaveAttribute("disabled");
    });

    test.tags("mobile");
    test("Retail - Pay button behavior", async () => {
        const store = await setupPosEnv();
        store.config.module_pos_restaurant = false;
        const order = store.addNewOrder();
        const screen = await mountWithCleanup(ProductScreen, {
            props: { orderUuid: order.uuid },
        });

        expect(Boolean(screen.swapButton)).toBe(false);
        expect("button:contains('cart')").toHaveClass("btn-secondary");
        expect(".pay-button:contains('Pay')").toHaveCount(1);
        expect(".pay-button:contains('Pay')").toHaveClass("btn-primary");
        expect(".pay-button:contains('Pay')").toHaveAttribute("disabled");

        await contains(".product:contains('TEST')").click();
        expect(".pay-button:contains('Pay')").toHaveClass("btn-primary");
        expect(".pay-button:contains('Pay')").not.toHaveAttribute("disabled");
    });
});

test.tags("desktop");
test("onWillRender replaces a finalized order with a new one that keeps its table and preset", async () => {
    const store = await setupPosEnv();
    const table = store.models["restaurant.table"].get(2);
    const preset = store.models["pos.preset"].get(1);
    const order = store.addNewOrder({ table_id: table, preset_id: preset });

    await mountWithCleanup(ProductScreen, { props: { orderUuid: order.uuid } });

    // Simulate the order being paid from another POS while this screen still shows it.
    order.state = "paid";
    await animationFrame();

    const newOrder = store.getOrder();
    expect(newOrder.id).not.toBe(order.id);
    expect(newOrder.table_id.id).toBe(table.id);
    expect(newOrder.preset_id.id).toBe(preset.id);
});

test("select existing order when preset requires order name", async () => {
    const store = await setupPosEnv();
    store.config.available_preset_ids = [1, 2, 3];
    store.session.state = "opened";
    const namePreset = store.models["pos.preset"].get(3);
    namePreset.use_timing = true;
    const order = await getFilledOrder(store, {
        floating_order_name: "The Other Order",
        preset_id: namePreset,
        preset_time: luxon.DateTime.now(),
    });
    order.setPreset(namePreset);
    const order2 = await getFilledOrder(store, { preset_id: 1 });
    store.setOrder(order2);
    await mountWithCleanup(ProductScreen, { props: { orderUuid: order2.uuid } });

    await click("button:contains(In)");
    // Select namePreset preset
    await waitFor(".modal-title:contains(Select preset)");
    await click("button:contains(Name Required Preset)");
    await waitFor(".modal-title:contains(Set Order Name)");
    await animationFrame();
    // Select Existing Order
    await click("button:contains(The Other Order)");
    await animationFrame();
    expect(".modal-dialog").toHaveCount(0);
    expect(store.models["pos.order"].get(order2.id)).toBeEmpty();
    const currentOrder = store.getOrder();
    expect(currentOrder.id).toBe(order.id);
    expect(currentOrder.preset_id.id).toBe(3);
    expect(currentOrder.getName()).toBe("The Other Order");
});

test.tags("desktop");
test("reprint button visibility on md size", async () => {
    await resize({ width: 820 });
    const store = await setupAndMountPosApp({ preparation_printer_ids: [1] });
    patch(store.ticketPrinter, {
        async generateIframe(_template, _data) {
            return document.createElement("iframe");
        },
        setIframeSizeFromPrinter(_iframe, _printer) {
            return;
        },
        async generateImage() {
            return "fake_image_data";
        },
        print() {
            return { successful: true };
        },
    });
    await Utils.clickTable("1");
    Utils.clickDisplayedProduct("Steel desk");
    await Utils.clickOrderButton();
    await animationFrame();
    await Utils.clickPlanButton();
    await advanceTime(300);
    await Utils.clickTable("1");
    await Utils.clickReprintButton();
    await waitFor(".floor-screen");
});

test("breakCombo with course allocation", async () => {
    const store = await setupPosEnv();
    const order = store.addNewOrder();

    order.config.use_course_allocation = true;

    const product1 = store.models["product.template"].get(7);
    const product2 = store.models["product.product"].get(8);

    product2.pos_categ_ids = [1];

    const screen = await mountWithCleanup(ProductScreen, {
        props: {
            orderUuid: order.uuid,
        },
    });
    screen.addProductToOrder(product1);

    await contains(".modal-dialog article[data-product-id='8']").click();
    await contains(".modal-dialog article[data-product-id='10']").click();
    await contains("button:contains('Add to order')").click();

    expect(order.courses[0].name).toBe("Default Course 2");
    expect(order.courses).toHaveLength(1);

    store.breakCombo(order.lines[0]);

    expect(order.courses[0].name).toBe("Default Course 1");
    expect(order.courses[1].name).toBe("Default Course 2");
    expect(order.courses).toHaveLength(2);

    order.removeOrderline(order.lines[0]);

    expect(order.getOrderlines()).toHaveLength(1);
    expect(order.courses).toHaveLength(1);
    expect(order.courses[0].name).toBe("Default Course 2");
});

test.tags("desktop");
test("removing a line keeps its course while other lines use it", async () => {
    const store = await setupPosEnv();
    const order = store.addNewOrder();
    order.config.use_course_allocation = true;
    const screen = await mountWithCleanup(ProductScreen, { props: { orderUuid: order.uuid } });

    await screen.addProductToOrder(store.models["product.template"].get(6));
    await screen.addProductToOrder(store.models["product.template"].get(8));
    expect(order.courses).toHaveLength(1);

    const line = screen.pos.getOrder().lines.find((l) => l.full_product_name === "Wood chair");
    store.getOrder().removeOrderline(line);

    expect(order.lines).toHaveLength(1);
    expect(order.courses).toHaveLength(1);
    expect(order.lines[0].course_id.name).toBe("Default Course 2");
});

test("lines of a deleted course stay visible", async () => {
    const store = await setupPosEnv();
    const order = store.addNewOrder();
    order.config.use_course_allocation = true;
    const screen = await mountWithCleanup(ProductScreen, { props: { orderUuid: order.uuid } });

    await screen.addProductToOrder(store.models["product.template"].get(5));
    await screen.addProductToOrder(store.models["product.template"].get(6));
    const course = order.lines.find((l) => l.full_product_name === "TEST 2").course_id;

    // Another device deleted the course while this order still has a line in it
    store.deviceSync.processDeletedRecords({ "restaurant.order.course": [course.id] });
    await animationFrame();

    expect(order.courses).toHaveLength(1);
    expect(order.lines).toHaveLength(2);
    expect(".orderline:contains('TEST 2')").toHaveCount(1);
});

test("Course timer: displays and updates durations only for fired courses", async () => {
    const store = await setupPosEnv();
    const order = store.addNewOrder();
    const course1 = store.addCourse();
    const course2 = store.addCourse();
    const course3 = store.addCourse();

    store.markCourseFired(course1);
    await advanceTime(60.5 * 60_000); // course 1 lasts 1h00m30s
    store.markCourseFired(course2);
    await advanceTime(15 * 60_000);

    await mountWithCleanup(ProductScreen, { props: { orderUuid: order.uuid } });
    await waitFor(".order-course-name");

    const getDurations = () =>
        [...document.querySelectorAll(".order-course-name span.ms-auto:not(.text-bg-info)")].map(
            (el) => el.textContent.trim()
        );

    expect(getDurations()).toEqual(["1h", "15'"]);

    await advanceTime(60_000);
    expect(getDurations()).toEqual(["1h", "16'"]);

    store.markCourseFired(course3);
    await advanceTime(60_000);
    expect(getDurations()).toEqual(["1h", "16'", "1'"]);
});

test("set default preset for floating order", async () => {
    const store = await setupPosEnv();
    store.config.available_preset_ids = [1, 2, 3];
    store.config.default_preset_id = 1;
    const order = store.addNewOrder();
    store.setOrder(order);
    await mountWithCleanup(ProductScreen, { props: { orderUuid: order.uuid } });
    await waitFor(".modal-title:contains(Select preset)");
    await click(".btn-close");
    expect(order.preset_id.id).toBe(1);
});
