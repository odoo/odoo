import { test, expect, animationFrame, advanceTime, getFixture } from "@odoo/hoot";
import { queryOne, waitFor } from "@odoo/hoot-dom";
import { Component, proxy, xml } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { getService, mountWithCleanup } from "@web/../tests/web_test_helpers";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { FloorScreen } from "@pos_restaurant/app/screens/floor_screen/floor_screen";
import { FloorPlan } from "@pos_restaurant/app/screens/floor_screen/floor_plan/floor_plan";
import { computeFloorPlanView } from "@pos_restaurant/app/services/floor_plan/utils/utils";

const { DateTime } = luxon;

definePosModels();

test("timer badge shows duration on floor screen table", async () => {
    const store = await setupPosEnv();
    const table = store.models["restaurant.table"].get(4);
    const order = store.addNewOrder({ table_id: table });
    order.create_date = DateTime.now().minus({ minutes: 15 });
    const course1 = store.addCourse();
    const course2 = store.addCourse();
    await mountWithCleanup(FloorScreen);
    const badge = `.o_fp_table[data-table_id="${table.id}"] .table-timer-badge`;
    await waitFor(badge);
    expect(queryOne(badge).textContent.trim()).toBe("15'");

    // Once fired, counts from the earliest fired course, not the first one
    store.markCourseFired(course2);
    await advanceTime(10 * 60_000);
    store.markCourseFired(course1);
    await advanceTime(60_000);
    expect(queryOne(badge).textContent.trim()).toBe("11'");
});

test("floor plan unmounted before the background image is loaded", async () => {
    await setupPosEnv();
    const floor = getService("pos_floor_plan").selectedFloor;
    const bgImageLoaded = Promise.withResolvers();
    patch(floor, { ensureBgImageLoaded: () => bgImageLoaded.promise });

    class Parent extends Component {
        static components = { FloorPlan };
        static template = xml`<FloorPlan t-if="this.state.show"/>`;

        setup() {
            this.state = proxy({ show: true });
        }
    }
    const parent = await mountWithCleanup(Parent);
    await waitFor(".o_fp_canvas");

    parent.state.show = false;
    await animationFrame();
    expect(".o_fp_canvas").toHaveCount(0);

    bgImageLoaded.resolve(true);
    await animationFrame();
    expect(".o_fp_canvas").toHaveCount(0);
});

test("computeFloorPlanView", () => {
    const view = (
        width,
        height,
        contentLeft,
        contentTop,
        containerWidth,
        containerHeight,
        smallestTableSize = 0
    ) =>
        computeFloorPlanView(
            { width, height, contentLeft, contentTop, smallestTableSize },
            { width: containerWidth, height: containerHeight }
        );
    // 1600x900 plan in 1200x700: shrunk to fit
    expect(view(1600, 900, 0, 0, 1200, 700)).toEqual({
        scale: 0.75,
        left: 0,
        top: 0,
    });
    // 1600x900 plan in 600x400: never below 50%, scrolls beyond
    expect(view(1600, 900, 0, 0, 600, 400)).toEqual({
        scale: 0.5,
        left: 0,
        top: 0,
    });
    // 800x500 plan in 1900x1000: unchanged
    expect(view(800, 500, 0, 0, 1900, 1000)).toEqual({ scale: 1, left: 0, top: 0 });
    // Single table around (800, 500) fitting the screen: unchanged, margin kept
    expect(view(900, 600, 800, 500, 1900, 1000)).toEqual({
        scale: 1,
        left: 0,
        top: 0,
    });
    // Tables between x=600 and x=1400 in 1000px: left margin removed instead of
    // shrinking, remaining space split on both sides, top margin kept as the height fits
    expect(view(1400, 500, 600, 100, 1000, 1000)).toEqual({
        scale: 1,
        left: 500,
        top: 0,
    });
    // Shrunk to fit the height: the overflowing width is centered
    expect(view(1400, 1000, 600, 0, 900, 700)).toEqual({
        scale: 0.7,
        left: 357,
        top: 0,
    });
    // Margin used first, then shrunk: content is 1000x500 in 750x1000
    expect(view(1200, 600, 200, 100, 750, 1000)).toEqual({
        scale: 0.75,
        left: 200,
        top: 0,
    });
    // Same with 80px tables: stops when they are 50px wide
    expect(view(1600, 900, 0, 0, 600, 400, 80)).toEqual({
        scale: 0.625,
        left: 0,
        top: 0,
    });
    // Container not laid out yet
    expect(view(1600, 900, 0, 0, 0, 0)).toEqual({ scale: 1, left: 0, top: 0 });
});

test("floor plan is shrunk down to its minimum scale, without its left margin", async () => {
    await setupPosEnv();
    const floorPlanStore = getService("pos_floor_plan");
    // Plan view, even on small screens (as with "Switch Floor View")
    floorPlanStore.storedFloorPlanStyle = "default";
    const size = floorPlanStore.selectedFloor.getSize();
    const elements = floorPlanStore.selectedFloor.getAllElements();
    expect(size.contentLeft).toBe(
        Math.floor(Math.min(...elements.map((el) => el.getBounds().left)))
    );
    expect(size.contentLeft).toBeGreaterThan(0);
    const tableSizes = elements
        .filter((el) => el.isTable)
        .map((t) => Math.min(t.width, t.height) * t.scale);
    expect(size.smallestTableSize).toBe(Math.min(...tableSizes));
    const scale = Math.max(0.5, 50 / size.smallestTableSize);

    const contentWidth = size.width - size.contentLeft;
    Object.assign(getFixture().style, {
        width: `${contentWidth * 0.3}px`,
        height: `${size.height}px`,
    });
    await mountWithCleanup(FloorPlan);
    await waitFor(".o_fp_canvas_inner");
    await animationFrame();
    const canvas = queryOne(".o_fp_canvas_inner");
    expect(canvas.style.transform).toBe(`scale(${scale}) translate(${-size.contentLeft}px, 0px)`);
    expect(canvas.style.getPropertyValue("--o-fp-text-zoom")).toBe(`${1 / Math.sqrt(scale)}`);
    // +20px padding as it overflows
    expect(queryOne(".o_fp_canvas").scrollWidth).toBe(Math.round(contentWidth * scale) + 20);
});

async function mountZoomableFloorPlan() {
    await setupPosEnv();
    getService("pos_floor_plan").storedFloorPlanStyle = "default";
    Object.assign(getFixture().style, { width: "800px", height: "600px" });
    await mountWithCleanup(FloorPlan);
    await waitFor(".o_fp_canvas_inner");
    await animationFrame();
    const canvas = queryOne(".o_fp_canvas_inner");
    return () => Number(canvas.style.transform.match(/scale\(([\d.]+)\)/)?.[1] ?? 1);
}

test("ctrl + wheel zooms the floor plan in, never below the fit", async () => {
    const getScale = await mountZoomableFloorPlan();
    const fitScale = getScale();
    const container = queryOne(".o_fp_canvas");
    const wheel = (options) =>
        container.dispatchEvent(
            new WheelEvent("wheel", { bubbles: true, cancelable: true, ...options })
        );
    // Without ctrl, the wheel scrolls as usual
    wheel({ deltaY: -200 });
    await animationFrame();
    expect(getScale()).toBe(fitScale);

    wheel({ deltaY: -200, ctrlKey: true });
    await animationFrame();
    expect(getScale()).toBeCloseTo(fitScale * Math.exp(0.4), { margin: 0.001 });

    wheel({ deltaY: 1000, ctrlKey: true });
    await animationFrame();
    expect(getScale()).toBe(fitScale);
});

test("pinching zooms the floor plan, within bounds", async () => {
    const getScale = await mountZoomableFloorPlan();
    const fitScale = getScale();
    const container = queryOne(".o_fp_canvas");
    const touch = (type, distance) => {
        const touches = [0, distance].map(
            (x, identifier) =>
                new Touch({ identifier, target: container, clientX: 100 + x, clientY: 100 })
        );
        container.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true, touches }));
    };

    touch("touchstart", 100);
    touch("touchmove", 150);
    await animationFrame();
    expect(getScale()).toBeCloseTo(fitScale * 1.5, { margin: 0.001 });

    // Never above twice the original size
    touch("touchmove", 1000);
    await animationFrame();
    expect(getScale()).toBeCloseTo(2, { margin: 0.001 });

    // Never below the fit, which keeps tables big enough to tap
    touch("touchmove", 10);
    await animationFrame();
    expect(getScale()).toBe(fitScale);
});

test("pinching zooms where the fingers are, and pans as they move", async () => {
    await setupPosEnv();
    const floorPlanStore = getService("pos_floor_plan");
    floorPlanStore.storedFloorPlanStyle = "default";
    const size = floorPlanStore.selectedFloor.getSize();
    // Overflows even unzoomed, so that the scroll is never clamped
    Object.assign(getFixture().style, {
        width: `${(size.width - size.contentLeft) * 0.3}px`,
        height: `${size.height * 0.3}px`,
    });
    await mountWithCleanup(FloorPlan);
    await waitFor(".o_fp_canvas_inner");
    await animationFrame();
    const canvas = queryOne(".o_fp_canvas_inner");
    const getScale = () => Number(canvas.style.transform.match(/scale\(([\d.]+)\)/)[1]);
    const container = queryOne(".o_fp_canvas");
    container.scrollLeft = 50;
    container.scrollTop = 50;
    const rect = container.getBoundingClientRect();
    const touch = (type, midX, midY, distance) => {
        const touches = [-distance / 2, distance / 2].map(
            (dx, identifier) =>
                new Touch({
                    identifier,
                    target: container,
                    clientX: rect.left + midX + dx,
                    clientY: rect.top + midY,
                })
        );
        container.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true, touches }));
    };
    const startScale = getScale();
    // Point of the plan under the fingers, unscaled (the scroll may not have reached 50)
    const planX = (container.scrollLeft + 100) / startScale;
    const planY = (container.scrollTop + 60) / startScale;

    touch("touchstart", 100, 60, 100);
    // Spread to 150% while moving right and down
    touch("touchmove", 130, 80, 150);
    await animationFrame();
    const scale = getScale();
    expect(scale).toBeCloseTo(startScale * 1.5, { margin: 0.001 });
    expect(container.scrollLeft).toBeWithin(planX * scale - 130 - 1, planX * scale - 130 + 1);
    expect(container.scrollTop).toBeWithin(planY * scale - 80 - 1, planY * scale - 80 + 1);

    // Same spread, moved back: pans only
    touch("touchmove", 100, 60, 150);
    await animationFrame();
    expect(getScale()).toBe(scale);
    expect(container.scrollLeft).toBeWithin(planX * scale - 100 - 1, planX * scale - 100 + 1);
    expect(container.scrollTop).toBeWithin(planY * scale - 60 - 1, planY * scale - 60 + 1);
});

test("the scroll position of a zoomed floor is restored at the reset zoom", async () => {
    await setupPosEnv();
    const floorPlanStore = getService("pos_floor_plan");
    floorPlanStore.storedFloorPlanStyle = "default";
    const size = floorPlanStore.selectedFloor.getSize();
    // Overflows even unzoomed
    Object.assign(getFixture().style, {
        width: `${(size.width - size.contentLeft) * 0.3}px`,
        height: `${size.height}px`,
    });
    await mountWithCleanup(FloorPlan);
    await waitFor(".o_fp_canvas_inner");
    await animationFrame();
    const container = queryOne(".o_fp_canvas");
    const zoom = Math.exp(0.4);
    container.dispatchEvent(
        new WheelEvent("wheel", { bubbles: true, cancelable: true, deltaY: -200, ctrlKey: true })
    );
    await animationFrame();
    // Below the largest unzoomed scroll, so that it is not clamped once restored
    container.scrollLeft = 100;
    const zoomedScrollLeft = container.scrollLeft;
    expect(zoomedScrollLeft).toBeGreaterThan(0);

    const floorId = floorPlanStore.selectedFloor.id;
    floorPlanStore.selectFloorById(floorPlanStore.floors.find((f) => f.id !== floorId).id);
    await animationFrame();
    floorPlanStore.selectFloorById(floorId);
    await animationFrame();
    const scrollLeft = queryOne(".o_fp_canvas").scrollLeft;
    expect(scrollLeft).toBeWithin(zoomedScrollLeft / zoom - 1, zoomedScrollLeft / zoom + 1);
});
