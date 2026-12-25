import {
    advanceTime,
    animationFrame,
    describe,
    expect,
    freezeTime,
    getFixture,
    mockFetch,
    test,
} from "@odoo/hoot";
import { click, drag, keyDown, keyUp, press, queryAll, waitFor } from "@odoo/hoot-dom";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import {
    getService,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { FloorScreen } from "@pos_restaurant/app/screens/floor_screen/floor_screen";
import {
    MoveOperation,
    GroupResizeOperation,
    MarqueeOperation,
    RotationOperation,
} from "@pos_restaurant/app/screens/floor_screen/floor_plan_editor/operations";
import { scaleElementGeometry } from "@pos_restaurant/app/screens/floor_screen/floor_plan_editor/operations/group_resize";
import { rotateElementGeometry } from "@pos_restaurant/app/screens/floor_screen/floor_plan_editor/operations/rotation";
import { SelectionGroup } from "@pos_restaurant/app/screens/floor_screen/floor_plan_editor/utils/selection_group";
import { Snapping } from "@pos_restaurant/app/screens/floor_screen/floor_plan_editor/utils/snapping";
import { DECOR_LIBRARY } from "@pos_restaurant/app/services/floor_plan/utils/decor_library";
import {
    DECOR_COLORS,
    getStaticSvgUrl,
    getSvgImageUrl,
    loadSvgAsset,
} from "@pos_restaurant/app/services/floor_plan/utils/decor_colors";
import { DecorColors } from "@pos_restaurant/app/screens/floor_screen/floor_plan_editor/edit_decor/decor_colors";
import { EditDecorProperties } from "@pos_restaurant/app/screens/floor_screen/floor_plan_editor/edit_decor/edit_decor";
import { CustomColorPicker } from "@pos_restaurant/app/screens/floor_screen/floor_plan_editor/edit_decor/custom_color_picker";
import { EditSelectionProperties } from "@pos_restaurant/app/screens/floor_screen/floor_plan_editor/edit_selection/edit_selection";

definePosModels();

function makeHandles() {
    return {
        actions: [],
        startAction(action) {
            this.actions.push(action);
        },
        follow() {},
        endAction() {
            this.actions.push("end");
        },
    };
}

const noSnapping = {
    findAllSnaps: () => ({ xSnaps: [], ySnaps: [] }),
    drawGuides() {},
    clearGuides() {},
};

function makeCanvas(width = 1000, height = 800) {
    const container = document.createElement("div");
    container.style.cssText = `position:relative;width:${width}px;height:${height}px;overflow:auto;`;
    const canvas = document.createElement("div");
    canvas.style.cssText = `position:relative;width:${width}px;height:${height}px;`;
    const guides = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    canvas.appendChild(guides);
    container.appendChild(canvas);
    getFixture().appendChild(container);
    return { container, canvas, guides };
}

function makeDomElement(canvas, element) {
    const el = document.createElement("div");
    el.id = `fpe-${element.uuid}`;
    el.style.cssText = `position:absolute;width:${element.width}px;height:${element.height}px;transform:translate(${element.left}px,${element.top}px);`;
    canvas.appendChild(el);
    return el;
}

function operationContext(canvas, container, floorElements, extra = {}) {
    const elements = floorElements.map((floorElement) => ({
        el: makeDomElement(canvas, floorElement),
        floorElement,
    }));
    return {
        ...elements[0],
        ...(elements.length > 1 && { elements, selectionGroup: new SelectionGroup(floorElements) }),
        event: { clientX: 0, clientY: 0 },
        canvasEl: canvas,
        scrollContainerEl: container,
        snapping: noSnapping,
        handles: makeHandles(),
        ...extra,
    };
}

async function setupEditor() {
    await setupPosEnv();
    const store = getService("pos_floor_plan");
    store.startEditMode();
    const { container, canvas, guides } = makeCanvas();
    const snapping = new Snapping(guides, store, container);
    return { store, container, canvas, snapping };
}

function getTables(store) {
    return [...store.getFloorTables()].sort((a, b) => a.left - b.left);
}

describe("floor plan editor operations", () => {
    test("move translates the element or the whole selection", async () => {
        const { store, container, canvas } = await setupEditor();
        const [t1, t2] = getTables(store);
        const drag = async (floorElements, clientX, clientY) => {
            const context = operationContext(canvas, container, floorElements);
            const operation = new MoveOperation(context);
            operation.onMove({ clientX, clientY });
            await animationFrame();
            return { ...context, updates: operation.stop().updates };
        };
        const single = await drag([t1], 30, 25);
        expect(single.updates).toEqual([
            { uuid: t1.uuid, data: { left: t1.left + 30, top: t1.top + 25 } },
        ]);
        expect(single.handles.actions).toEqual(["move", "end"]);
        expect(single.el.style.transform).toBe(
            `translate(${t1.left + 30}px, ${t1.top + 25}px) rotate(0deg)`
        );

        const { updates } = await drag([t1, t2], 40, 20);
        expect(updates).toEqual([
            { uuid: t1.uuid, data: { left: t1.left + 40, top: t1.top + 20 } },
            { uuid: t2.uuid, data: { left: t2.left + 40, top: t2.top + 20 } },
        ]);
        const before = [t1.left, t2.left];
        store.updateElements(updates);
        expect([t1.left, t2.left]).toEqual([before[0] + 40, before[1] + 40]);
        store.undo();
        expect([t1.left, t2.left]).toEqual(before);
        store.redo();
        expect([t1.left, t2.left]).toEqual([before[0] + 40, before[1] + 40]);
        store.undo();

        const group = new SelectionGroup([t1, t2]);
        const [first, second] = (await drag([t1, t2], -100000, -100000)).updates;
        const dx = first.data.left - t1.left;
        const dy = first.data.top - t1.top;
        expect(group.left + dx).toBe(-(group.width - 50));
        expect(group.top + dy).toBe(-(group.height - 50));
        expect(second.data).toEqual({ left: t2.left + dx, top: t2.top + dy });
    });

    test("operations do not start below their threshold", async () => {
        const { store, container, canvas } = await setupEditor();
        const [t1, t2] = getTables(store);
        const context = operationContext(canvas, container, [t1, t2]);
        const move = new MoveOperation(context);
        move.onMove({ clientX: 3, clientY: 2 });
        await animationFrame();
        expect(move.isStarted()).toBe(false);
        expect(move.stop()).toBe(false);
        expect(context.handles.actions).toEqual([]);

        const groupResize = new GroupResizeOperation({ ...context, position: "se" });
        groupResize.onMove({ clientX: 2, clientY: 2 });
        expect(groupResize.stop()).toBe(false);

        const marquee = new MarqueeOperation({
            event: context.event,
            canvasEl: canvas,
            marqueeEl: null,
            floorPlanStore: store,
        });
        marquee.onMove({ clientX: 2, clientY: 1 });
        expect(marquee.stop()).toBe(false);
    });

    test("move snaps to a neighbour edge, unless ctrl is pressed", async () => {
        const { store, container, canvas, snapping } = await setupEditor();
        const [t1, t2, t3] = getTables(store);
        const dragDown = async (ctrlKey) => {
            const operation = new MoveOperation(
                operationContext(canvas, container, [t1, t2], { snapping })
            );
            const target = t3.height + 3;
            for (let y = 10; ; y = Math.min(y + 10, target)) {
                operation.onMove({ clientX: 0, clientY: y, ctrlKey });
                await animationFrame();
                if (y === target) {
                    break;
                }
            }
            return operation.stop().updates[0].data.top;
        };
        expect(await dragDown(false)).toBe(t3.top + t3.height);
        expect(await dragDown(true)).toBe(t1.top + t3.height + 3);
    });
});

describe("floor plan editor multi selection", () => {
    test.tags("desktop");
    test("toggle selection and selection group bounds", async () => {
        const { store } = await setupEditor();
        const [t1, t2, t3] = getTables(store);
        store.selectElementByUuid(t1.uuid);
        store.selectElementByUuid(t2.uuid, { toggle: true });
        expect(store.hasMultiSelection).toBe(true);
        expect(store.selectedElementUuids).toEqual([t1.uuid, t2.uuid]);
        expect(store.selectedElement).toBe(t2);
        store.selectElementByUuid(t1.uuid, { toggle: true });
        expect(store.hasMultiSelection).toBe(false);
        expect(store.selectedElement).toBe(t2);
        store.selectElementsByUuid([t1.uuid, t3.uuid]);
        const group = new SelectionGroup(store.selectedElements);
        expect(group.left).toBe(t1.left);
        expect(group.top).toBe(t1.top);
        expect(group.width).toBe(t3.left + t3.width - t1.left);
        expect(group.height).toBe(t1.height);
        store.selectElementByUuid(t2.uuid);
        expect(store.selectedElementUuids).toEqual([t2.uuid]);
        store.selectElementByUuid(null);
        expect(store.selectedElements).toEqual([]);
    });

    test("group resize scales the elements around the opposite corner", async () => {
        const { store, canvas } = await setupEditor();
        const [t1, t2] = getTables(store);
        const elements = [t1, t2].map((floorElement) => ({
            el: makeDomElement(canvas, floorElement),
            floorElement,
        }));
        const group = new SelectionGroup([t1, t2]);
        const resize = (position, clientX, clientY) => {
            const operation = new GroupResizeOperation({
                elements,
                selectionGroup: group,
                position,
                event: { clientX: 0, clientY: 0 },
                handles: makeHandles(),
            });
            operation.onMove({ clientX, clientY });
            const { updates } = operation.stop();
            expect(Math.round(operation.factor * 1000)).toBe(1500);
            return updates;
        };
        const [se1, se2] = resize("se", group.width / 2, group.height / 2);
        expect(se1.data).toEqual({ left: t1.left, top: t1.top, width: 150, height: 150, scale: 1 });
        expect(se2.data).toEqual({
            left: Math.round(group.left + (t2.left - group.left) * 1.5),
            top: t2.top,
            width: 150,
            height: 150,
            scale: 1,
        });
        const [nw1, nw2] = resize("nw", -group.width / 2, -group.height / 2);
        expect(nw2.data.left + nw2.data.width).toBe(group.left + group.width);
        expect(nw1.data.top + nw1.data.height).toBe(group.top + group.height);
        expect(nw1.data.width).toBe(Math.round(t1.width * 1.5));
    });

    test("group resize keeps minimum sizes", async () => {
        const { store, canvas } = await setupEditor();
        const [t1, t2] = getTables(store);
        const group = new SelectionGroup([t1, t2]);
        const operation = new GroupResizeOperation({
            elements: [t1, t2].map((floorElement) => ({
                el: makeDomElement(canvas, floorElement),
                floorElement,
            })),
            selectionGroup: group,
            position: "se",
            event: { clientX: 0, clientY: 0 },
            handles: makeHandles(),
        });
        operation.onMove({ clientX: -100000, clientY: -100000 });
        const { updates } = operation.stop();
        expect(operation.factor).toBe(40 / Math.max(group.width, group.height));
        expect(updates[0].data.left).toBe(t1.left);
        expect(updates.every(({ data }) => data.width > 0 && data.height > 0)).toBe(true);

        const size = (element, factor) => {
            const { width, height } = scaleElementGeometry(element, 0, 0, factor);
            return [width, height];
        };
        expect(size({ left: 0, top: 0, width: 10, height: 6, scale: 1 }, 0.03)).toEqual([10, 6]);
        expect(size({ left: 0, top: 0, width: 100, height: 100, scale: 1 }, 0.03)).toEqual([
            10, 10,
        ]);
        const line = { left: 100, top: 100, width: 200, height: 6, scale: 1, isLine: true };
        expect(scaleElementGeometry(line, 0, 0, 2)).toEqual({
            left: 200,
            top: 203,
            width: 400,
            height: 6,
            scale: 1,
        });
        const text = { left: 100, top: 100, width: 80, height: 20, scale: 1, isText: true };
        expect(scaleElementGeometry(text, 0, 0, 2)).toEqual({
            left: 240,
            top: 210,
            width: 80,
            height: 20,
            scale: 2,
        });
    });

    test("rotation turns the element or the whole selection around its center", async () => {
        const { store, container, canvas } = await setupEditor();
        const [t1, t2] = getTables(store);
        const start = [t1.left, t1.top, t1.rotation];
        const rect = canvas.getBoundingClientRect();
        const rotate = (floorElements) => {
            const context = operationContext(canvas, container, floorElements);
            const { left, top, width, height } = context.selectionGroup || floorElements[0];
            const pivotX = rect.left + left + width / 2;
            const pivotY = rect.top + top + height / 2;
            const operation = new RotationOperation({
                ...context,
                event: { clientX: pivotX + 100, clientY: pivotY },
            });
            operation.onMove({ clientX: pivotX + 2, clientY: pivotY + 100 });
            return operation.stop().updates;
        };
        expect(rotate([t1])).toEqual([
            { uuid: t1.uuid, data: { left: t1.left, top: t1.top, rotation: 90 } },
        ]);

        const group = new SelectionGroup([t1, t2]);
        const pivotX = group.left + group.width / 2;
        const pivotY = group.top + group.height / 2;
        const updates = rotate([t1, t2]);
        const centerX = t1.left + t1.width / 2;
        const centerY = t1.top + t1.height / 2;
        expect(updates[0].data).toEqual({
            left: Math.round(pivotX - (centerY - pivotY) - t1.width / 2),
            top: Math.round(pivotY + (centerX - pivotX) - t1.height / 2),
            rotation: 90,
        });
        store.updateElements(updates);
        expect(t2.rotation).toBe(90);
        store.undo();
        expect([t1.left, t1.top, t1.rotation]).toEqual(start);

        const line = { left: 100, top: 99, width: 100, height: 2, isLine: true };
        expect(rotateElementGeometry(line, 150, 100, 180)).toEqual({
            left: 200,
            top: 99,
            rotation: 180,
        });
    });

    test("marquee selects the intersecting elements, and walls it contains", async () => {
        const { store, canvas } = await setupEditor();
        const [t1, t2, t3] = getTables(store);
        const rect = canvas.getBoundingClientRect();
        const select = (left, top, right, bottom) => {
            const operation = new MarqueeOperation({
                event: { clientX: rect.left + left, clientY: rect.top + top },
                canvasEl: canvas,
                marqueeEl: null,
                floorPlanStore: store,
            });
            operation.onMove({ clientX: rect.left + right, clientY: rect.top + bottom });
            return operation.stop().uuids;
        };
        expect(select(t1.left - 20, t1.top - 20, t2.left + 10, t2.top + 10)).toEqual([
            t1.uuid,
            t2.uuid,
        ]);
        const wall = store.addDecor("rect", {
            onlyBorder: true,
            borderWidth: 2,
            borderColor: "black",
            left: t1.left - 60,
            top: t1.top - 60,
            width: 600,
            height: 400,
        });
        const inside = select(t1.left - 20, t1.top - 20, t1.left + 10, t1.top + 10);
        expect(inside).toInclude(t1.uuid);
        expect(inside).not.toInclude(wall.uuid);
        expect(inside).not.toInclude(t3.uuid);
        const around = select(wall.left - 10, wall.top - 10, wall.left + 610, wall.top + 410);
        expect(around).toInclude(wall.uuid);
    });

    test.tags("desktop");
    test("delete and duplicate a multi selection are single history steps", async () => {
        const { store } = await setupEditor();
        const [t1, t2] = getTables(store);
        const count = store.getFloorTables().length;
        store.selectElementsByUuid([t1.uuid, t2.uuid]);
        store.removeElements(store.selectedElementUuids);
        expect(store.getFloorTables().length).toBe(count - 2);
        expect(store.selectedElements).toEqual([]);
        store.undo();
        expect(store.getFloorTables().length).toBe(count);
        store.redo();
        expect(store.getFloorTables().length).toBe(count - 2);
        store.undo();

        const [d1, d2] = store.duplicateElements([t1.uuid, t2.uuid]);
        expect(store.getFloorTables().length).toBe(count + 2);
        expect(d1.left).toBe(t1.left + 20);
        expect(d2.left).toBe(t2.left + 20);
        expect(store.selectedElementUuids).toEqual([d1.uuid, d2.uuid]);
        store.undo();
        expect(store.getFloorTables().length).toBe(count);
    });

    test("align elements, each group as one block", async () => {
        const { store } = await setupEditor();
        const [t1, t2, t3] = getTables(store);
        store.updateElement(t2.uuid, { top: t1.top + 40, height: 60 });
        const uuids = [t1.uuid, t2.uuid, t3.uuid];

        store.alignElements(uuids, "top");
        expect(t2.top).toBe(t1.top);
        store.alignElements(uuids, "bottom");
        expect(t2.top).toBe(t1.top + t1.height - 60);
        store.alignElements(uuids, "middle");
        expect(t2.top).toBe(t1.top + (t1.height - 60) / 2);

        const left = t1.left;
        store.alignElements(uuids, "left");
        expect([t1.left, t2.left, t3.left]).toEqual([left, left, left]);
        store.undo();
        expect(t1.left).toBe(left);
        expect(t3.left).not.toBe(left);
        store.alignElements(uuids, "right");
        const right = t3.left + t3.width;
        expect(t1.left + t1.width).toBe(right);
        expect(t2.left + t2.width).toBe(right);
        store.undo();
        store.alignElements(uuids, "center");
        const center = (t1.left + t3.left + t3.width) / 2;
        expect(t2.left + t2.width / 2).toBe(center);

        const [d1, d2, d3, d4] = [
            [100, 100],
            [180, 130],
            [400, 250],
            [480, 310],
        ].map(([left, top]) => store.addDecor("rect", { left, top, width: 50, height: 50 }));
        store.groupElements([d1.uuid, d2.uuid]);
        store.groupElements([d3.uuid, d4.uuid]);
        const offsets = [d2.top - d1.top, d4.top - d3.top];
        store.alignElements([d1.uuid, d2.uuid, d3.uuid, d4.uuid], "top");
        expect(Math.min(d1.top, d2.top)).toBe(Math.min(d3.top, d4.top));
        expect([d2.top - d1.top, d4.top - d3.top]).toEqual(offsets);
    });
});

describe("floor plan editor groups", () => {
    test.tags("desktop");
    test("group and ungroup elements", async () => {
        const { store } = await setupEditor();
        const [t1, t2, t3] = getTables(store);
        store.selectElementsByUuid([t1.uuid, t2.uuid]);
        expect(store.canGroupSelection).toBe(true);
        expect(store.isSelectionGrouped()).toBe(false);
        const groupId = store.groupElements(store.selectedElementUuids);
        expect(t1.groupId).toBe(groupId);
        expect(t2.groupId).toBe(groupId);
        expect(t1.raw.groupId).toBe(groupId);
        expect(store.isSelectionGrouped()).toBe(true);
        expect(store.canGroupSelection).toBe(false);

        store.selectElementByUuid(null);
        store.selectElementByUuid(t1.uuid);
        expect(store.selectedElementUuids).toEqual([t2.uuid, t1.uuid]);
        expect(store.selectedElement).toBe(t1);

        store.selectElementByUuid(t3.uuid);
        store.selectElementByUuid(t2.uuid, { toggle: true });
        expect(store.selectedElementUuids).toEqual([t3.uuid, t1.uuid, t2.uuid]);
        expect(store.isSelectionGrouped()).toBe(false);
        store.selectElementByUuid(t1.uuid, { toggle: true });
        expect(store.selectedElementUuids).toEqual([t3.uuid]);

        store.selectElementsByUuid([t2.uuid]);
        expect(store.selectedElementUuids).toEqual([t2.uuid, t1.uuid]);
        store.selectElementByUuid(t2.uuid, { expandGroups: false });
        expect(store.selectedElementUuids).toEqual([t2.uuid]);
        store.selectElementByUuid(t1.uuid, { toggle: true, expandGroups: false });
        expect(store.selectedElementUuids).toEqual([t2.uuid, t1.uuid]);

        store.undo();
        expect(t1.groupId).toBe(undefined);
        expect(t2.groupId).toBe(undefined);
        store.redo();
        expect(t1.groupId).toBe(groupId);

        store.ungroupElements([t1.uuid, t2.uuid]);
        expect(t1.groupId).toBe(null);
        expect(t1.raw.groupId).toBe(undefined);
        store.selectElementByUuid(t1.uuid);
        expect(store.selectedElementUuids).toEqual([t1.uuid]);
        const index = store.history.index;
        store.ungroupElements([t3.uuid]);
        expect(store.history.index).toBe(index);
    });

    test.tags("desktop");
    test("a counter preset is added as one group", async () => {
        const { store } = await setupEditor();
        const counter = DECOR_LIBRARY.flatMap((group) => group.items).find(
            (item) => item.name === "counter"
        );
        const decors = store.addDecorGroup(counter.parts, { left: 100, top: 50 });
        expect(decors.map((decor) => decor.name)).toEqual([
            "bar-corner-left.svg",
            "bar.svg",
            "bar-corner.svg",
        ]);
        expect(decors.map((decor) => decor.left)).toEqual([100, 179, 578]);
        expect(new Set(decors.map((decor) => decor.groupId)).size).toBe(1);
        expect(decors[0].groupId).not.toBe(undefined);
        expect([...store.selectedElementUuids].sort()).toEqual(
            decors.map((decor) => decor.uuid).sort()
        );
        store.undo();
        expect(decors.every((decor) => !store.getElementByUuid(decor.uuid))).toBe(true);
    });

    test.tags("desktop");
    test("duplicating groups", async () => {
        const { store } = await setupEditor();
        const [t1, t2, t3] = getTables(store);
        const groupId = store.groupElements([t1.uuid, t2.uuid]);
        const [d1, d2] = store.duplicateElements([t1.uuid, t2.uuid]);
        expect(d1.groupId).toBe(d2.groupId);
        expect(d1.groupId).not.toBe(groupId);
        const [copy, other] = store.duplicateElements([t1.uuid, t3.uuid]);
        expect([copy.raw.groupId, other.raw.groupId]).toEqual([undefined, undefined]);
        expect(store.getGroupElements(groupId)).toEqual([t1, t2]);

        const rects = ["red", "blue", "green"].map((color, i) =>
            store.addDecor("rect", { color, left: 10 + i * 20, top: 10, width: 100, height: 100 })
        );
        store.groupElements(rects.map((rect) => rect.uuid));
        store.selectElementByUuid(rects[0].uuid);
        expect(store.selectedElementUuids.at(-1)).toBe(rects[0].uuid);
        store.duplicateElements(store.selectedElementUuids);
        const colors = store.getFloorDecorElements().map((decor) => decor.color);
        expect(colors.slice(-3)).toEqual(["red", "blue", "green"]);
    });

    test("edit the colors of several decors", async () => {
        const { store } = await setupEditor();
        const [chair, otherChair] = [0, 1].map((i) =>
            store.addDecor("image", {
                name: "chair.svg",
                left: 100 + i * 100,
                top: 400,
                width: 50,
                height: 50,
            })
        );
        store.updateElements(
            [chair, otherChair].map(({ uuid }) => ({
                uuid,
                data: { colors: { fabric: "#ff0000" } },
            }))
        );
        expect(chair.getColor("fabric")).toBe("#ff0000");
        expect(chair.getColor("fabric2")).toBe("#a88f72");
        expect(otherChair.raw.colors).toEqual({ fabric: "#ff0000" });
        store.undo();
        expect([chair.raw.colors, otherChair.raw.colors]).toEqual([undefined, undefined]);

        store.updateElement(chair.uuid, { colors: { fabric: "#ff0000" } }, { batched: true });
        store.updateElement(chair.uuid, { colors: { fabric: "#00ff00" } });
        expect(chair.getColor("fabric")).toBe("#00ff00");
        store.undo();
        expect(chair.colors).toEqual({});
        expect(chair.getColor("fabric")).toBe("#cdb79b");

        store.updateElement(otherChair.uuid, { colors: { fabric2: "#0000ff" } });
        const planter = store.addDecor("image", { name: "planter-1.svg", width: 80, height: 60 });
        const updateElements = (updates, options) => store.updateElements(updates, options);
        const colors = await mountWithCleanup(DecorColors, {
            props: { elements: [chair, otherChair], updateElements },
        });
        colors.setTokenColor("fabric", "#ff0000");
        expect(chair.colors).toEqual({ fabric: "#ff0000" });
        expect(otherChair.colors).toEqual({ fabric: "#ff0000", fabric2: "#0000ff" });
        const mixed = await mountWithCleanup(DecorColors, {
            props: { elements: [chair, planter], updateElements },
        });
        expect(mixed.colorTokens).toEqual([]);
        colors.resetColors();
        expect([chair.colors, otherChair.colors]).toEqual([{}, {}]);
    });
});

describe("floor plan editor decor colors", () => {
    test("svg decors without color tokens keep the background rendering", async () => {
        const { store } = await setupEditor();
        mockFetch((input) =>
            String(input).endsWith("/plant.svg")
                ? new Response(
                      '<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512"><path d="M0 0h9v9z"/></svg>'
                  )
                : new Response(
                      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 50 50"><path style="fill:var(--fp-picto,#000)" d="M0 0h9v9z"/></svg>'
                  )
        );
        const plant = store.addDecor("image", { name: "plant.svg", width: 50, height: 50 });
        const toilet = store.addDecor("image", { name: "toilet.svg", width: 60, height: 60 });
        await loadSvgAsset(plant.url);
        await loadSvgAsset(toilet.url);
        expect(plant.svgAsset).toBe(null);
        expect(plant.getCssStyle()).toInclude("background-image");
        expect(toilet.colorTokens).toEqual(["picto"]);
        expect(toilet.getCssStyle()).toInclude('background-image: url("data:image/svg+xml,');
        expect(toilet.getCssStyle()).toInclude(encodeURIComponent("fill:#000000"));
    });

    test("decors accept a custom color", async () => {
        const { store } = await setupEditor();
        const zone = store.addDecor("rect", {
            left: 10,
            top: 10,
            width: 100,
            height: 60,
            color: "orange",
        });
        const panel = await mountWithCleanup(EditDecorProperties, {
            props: {
                element: zone,
                updateElement: (uuid, values, options) =>
                    store.updateElement(uuid, values, options),
                moveLayer: () => {},
            },
        });
        panel.setCustomColor("color", "#5c5c5c");
        expect(zone.color).toBe("#5c5c5c");
        expect(zone.raw.color).toBe("#5c5c5c");
        store.updateElement(zone.uuid, { borderWidth: 0 });
        expect(panel.hasBorder).toBe(false);
        panel.selectBorderColor("blue");
        expect([zone.borderColor, zone.borderWidth]).toEqual(["blue", 2]);
        expect(panel.hasBorder).toBe(true);

        const named = await mountWithCleanup(CustomColorPicker, {
            props: { value: "black", onPick: () => {} },
        });
        expect(named.isCustom).toBe(false);
        expect(named.hexValue).toBe("#141414");
        const custom = await mountWithCleanup(CustomColorPicker, {
            props: { value: "#5c5c5c", onPick: () => {} },
        });
        expect(custom.isCustom).toBe(true);
        expect(custom.hexValue).toBe("#5c5c5c");

        const chair = store.addDecor("image", {
            name: "chair.svg",
            width: 50,
            height: 50,
            colors: { fabric: "red;background:url(x)", wood: "#123456" },
        });
        expect(chair.getColor("fabric")).toBe(DECOR_COLORS.fabric);
        expect(chair.getColor("wood")).toBe("#123456");
    });

    test("decors can be made transparent", async () => {
        const { store } = await setupEditor();
        const [plant, tree] = ["plant-small.svg", "tree.svg"].map((name, i) =>
            store.addDecor("image", { name, left: 10 + i * 100, top: 10, width: 60, height: 60 })
        );
        expect(plant.raw.opacity).toBe(undefined);
        expect(plant.getCssStyle()).not.toInclude("opacity");
        const panel = await mountWithCleanup(EditSelectionProperties, {
            props: {
                elements: [plant, tree],
                align: () => {},
                updateElements: (updates, options) => store.updateElements(updates, options),
            },
        });
        panel.setTransparency({ target: { value: 40 } });
        expect([plant.opacity, tree.opacity]).toEqual([0.6, 0.6]);
        expect(plant.raw.opacity).toBe(0.6);
        expect(plant.getCssStyle()).toInclude("opacity:0.6");
        store.undo();
        expect([plant.raw.opacity, tree.raw.opacity]).toEqual([undefined, undefined]);

        const wall = store.addDecor("line", {
            left: 10,
            top: 200,
            width: 200,
            height: 2,
            group: "lw",
        });
        expect(wall.raw.opacity).toBe(undefined);
        store.updateElement(wall.uuid, { opacity: 0.5 });
        expect(wall.raw.opacity).toBe(0.5);
        expect(wall.getCssStyle()).toInclude("opacity:0.5");
        const reloaded = store.createDecorFromData({ ...wall.raw });
        expect(reloaded.opacity).toBe(0.5);
    });

    test("shapes saved by previous versions keep their rendering", async () => {
        const { store } = await setupEditor();
        const zone = store.addDecor("rect", {
            left: 10,
            top: 10,
            width: 120,
            height: 100,
            color: "orange",
            borderWidth: 0,
            roundedCorner: 12,
        });
        expect(zone.getCssStyle()).not.toInclude("border-radius");
        const colorless = store.addDecor("rect", {
            left: 200,
            top: 10,
            width: 120,
            height: 100,
            opacity: 0.5,
            borderWidth: 2,
            borderColor: "black",
        });
        expect(colorless.getCssStyle()).not.toInclude("opacity");
        const text = store.addDecor("text", { left: 10, top: 200, text: "Bar", opacity: 0.5 });
        expect(text.getCssStyle()).not.toInclude("opacity");

        const line = store.addDecor("line", {
            left: 10,
            top: 10,
            width: 150,
            height: 5,
            borderStyle: "dashed",
            color: "red",
        });
        expect([line.style, line.color]).toEqual(["dashed", "red"]);
        const reloaded = store.createDecorFromData({ ...line.raw });
        expect([reloaded.style, reloaded.color]).toEqual(["dashed", "red"]);
        const fromBorderColor = store.createDecorFromData({
            shape: "line",
            width: 100,
            height: 5,
            borderColor: "blue",
        });
        expect(fromBorderColor.color).toBe("blue");
    });

    test("svg colors are written into an image url, for library files only", async () => {
        expect(getStaticSvgUrl("chair.svg")).toBe("/pos_restaurant/static/floor_plan/chair.svg");
        expect(getStaticSvgUrl("../../../web/content/1/x.svg")).toBe(null);
        expect(getStaticSvgUrl("photo.png")).toBe(null);
        expect(getStaticSvgUrl(undefined)).toBe(null);
        const asset = {
            text: '<svg xmlns="http://www.w3.org/2000/svg"><path style="fill:var(--fp-wood,#c9b08f);stroke:var(--fp-line)"/></svg>',
            tokens: ["wood", "line"],
        };
        const colors = { wood: "#ff0000" };
        const url = getSvgImageUrl(asset, (token) => colors[token]);
        expect(url).toBe(
            "data:image/svg+xml," +
                encodeURIComponent(
                    '<svg xmlns="http://www.w3.org/2000/svg"><path style="fill:#ff0000;stroke:currentColor"/></svg>'
                )
        );
        expect(getSvgImageUrl(asset, (token) => colors[token])).toBe(url);
        colors.wood = undefined;
        expect(decodeURIComponent(getSvgImageUrl(asset, (token) => colors[token]))).toInclude(
            "fill:#c9b08f"
        );
    });
});

describe("floor plan editor layers and limits", () => {
    function getLayers(store) {
        return store.getFloorDecorElements().map((decor) => decor.uuid);
    }

    test("undo of a deletion puts the decors back in their layer", async () => {
        const { store } = await setupEditor();
        const [red, blue, green] = ["red", "blue", "green"].map((color, i) =>
            store.addDecor("rect", { color, left: 10 + i * 20, top: 10, width: 100, height: 100 })
        );
        const layers = getLayers(store);
        store.removeElements([green.uuid, red.uuid, blue.uuid]);
        store.undo();
        expect(getLayers(store)).toEqual(layers);
        store.redo();
        store.undo();
        expect(getLayers(store)).toEqual(layers);
        store.removeElement(blue.uuid);
        store.undo();
        expect(getLayers(store)).toEqual(layers);
    });

    test("small screens keep a single selected element", async () => {
        const { store } = await setupEditor();
        patchWithCleanup(store.ui, { isSmall: () => true });
        const [t1, t2] = getTables(store);
        const groupId = store.groupElements([t1.uuid, t2.uuid]);
        store.selectElementByUuid(t1.uuid);
        expect(store.selectedElementUuids).toEqual([t1.uuid]);
        const copy = store.duplicateElement(t1.uuid);
        expect(copy.raw.groupId).toBe(undefined);
        expect(store.getGroupElements(groupId)).toEqual([t1, t2]);
        expect(store.selectedElementUuids).toEqual([copy.uuid]);
        store.duplicateElements([t1.uuid, t2.uuid]);
        expect(store.selectedElements).toHaveLength(1);
        const counter = DECOR_LIBRARY.flatMap((group) => group.items).find(
            (item) => item.name === "counter"
        );
        store.addDecorGroup(counter.parts, { left: 0, top: 0 });
        expect(store.selectedElements).toHaveLength(1);
    });

    test("deleting several tables with draft orders warns once", async () => {
        const { store } = await setupEditor();
        const [t1, t2, t3] = getTables(store);
        for (const table of [t1, t2]) {
            patchWithCleanup(table.record, { getOrders: () => [{ state: "draft" }] });
        }
        let warnings = 0;
        patchWithCleanup(store.dialog, { add: () => warnings++ });
        store.removeElements([t1.uuid, t2.uuid, t3.uuid]);
        expect(warnings).toBe(1);
        expect(store.getElementByUuid(t1.uuid)).toBe(t1);
        expect(store.getElementByUuid(t3.uuid)).toBe(undefined);
    });

    test("an svg that failed to load is fetched again", async () => {
        let calls = 0;
        mockFetch(() => {
            calls++;
            if (calls === 1) {
                throw new TypeError("Failed to fetch");
            }
            return new Response(
                '<svg xmlns="http://www.w3.org/2000/svg"><path style="fill:var(--fp-wood,#000)"/></svg>'
            );
        });
        const url = getStaticSvgUrl("network-retry.svg");
        expect(await loadSvgAsset(url)).toBe(null);
        expect((await loadSvgAsset(url)).tokens).toEqual(["wood"]);
    });
});

describe("floor plan editor component", () => {
    test.tags("desktop");
    test("handles follow the element on undo", async () => {
        await setupPosEnv();
        const store = getService("pos_floor_plan");
        store.startEditMode();
        const [t1] = getTables(store);
        await mountWithCleanup(FloorScreen);
        await waitFor(`.o_fp_canvas_inner #fpe-${t1.uuid}`);
        await click(`#fpe-${t1.uuid}`);
        await animationFrame();
        const before = queryAll(".o_fp_handles")[0].style.transform;

        store.updateElement(t1.uuid, { left: t1.left + 100 });
        await animationFrame();
        store.undo();
        await animationFrame();
        expect(queryAll(".o_fp_handles")[0].style.transform).toBe(before);
    });

    test.tags("desktop");
    test("ctrl-click selects several elements, align and delete them", async () => {
        await setupPosEnv();
        const store = getService("pos_floor_plan");
        store.startEditMode();
        const [t1, t2] = getTables(store);
        store.updateElement(t2.uuid, { top: t1.top + 40 });
        await mountWithCleanup(FloorScreen);
        await waitFor(`.o_fp_canvas_inner #fpe-${t1.uuid}`);

        await click(`#fpe-${t1.uuid}`);
        await animationFrame();
        expect(store.selectedElementUuids).toEqual([t1.uuid]);
        expect(".o_fp_action_menu .o_align_top").toHaveCount(0);

        await keyDown("Control");
        await click(`#fpe-${t2.uuid}`);
        await keyUp("Control");
        await animationFrame();
        expect(store.selectedElementUuids).toEqual([t1.uuid, t2.uuid]);
        expect(".o_fp_shape.o_fp_multi_selected").toHaveCount(2);
        expect(".o_fp_handles .o_fp_rotation_handle").toHaveCount(1);

        await click(".o_fp_action_menu .o_group");
        await animationFrame();
        expect(".o_fp_shape.o_fp_multi_selected").toHaveCount(0);
        await click(".o_fp_action_menu .o_ungroup");
        await animationFrame();
        expect(".o_fp_shape.o_fp_multi_selected").toHaveCount(2);
        expect(".o_fp_action_menu .o_align_top").toHaveCount(0);

        await click(".o_fp_action_menu .o_edit");
        await animationFrame();
        await click(".o_fp_edit_menu .o_align_top");
        await animationFrame();
        expect(t2.top).toBe(t1.top);

        const count = store.getFloorTables().length;
        await press("Delete");
        await animationFrame();
        expect(store.getFloorTables().length).toBe(count - 2);
        expect(queryAll(".o_fp_shape.o_fp_multi_selected")).toHaveLength(0);
        store.undo();
        await animationFrame();
        expect(store.getFloorTables().length).toBe(count);
    });

    test.tags("desktop");
    test("a group with one table shows the table properties", async () => {
        await setupPosEnv();
        const store = getService("pos_floor_plan");
        store.startEditMode();
        const [t1] = getTables(store);
        const rect = store.addDecor("rect", { left: t1.left - 30, top: t1.top, width: 20 });
        store.groupElements([t1.uuid, rect.uuid]);
        await mountWithCleanup(FloorScreen);
        await waitFor(`.o_fp_canvas_inner #fpe-${t1.uuid}`);

        store.selectElementsByUuid([t1.uuid]);
        await animationFrame();
        await click(".o_fp_action_menu .o_edit");
        await animationFrame();
        expect(".o_fp_edit_menu input[type='number']").toHaveValue(t1.tableNumber);
        expect(".o_fp_edit_menu").toHaveText(/Transparency/);
        expect(".o_fp_edit_menu .o_align_top").toHaveCount(0);
    });

    test.tags("desktop");
    test("arrow keys move a multi selection in a single history step", async () => {
        await setupPosEnv();
        const store = getService("pos_floor_plan");
        store.startEditMode();
        const [t1, t2] = getTables(store);
        await mountWithCleanup(FloorScreen);
        await waitFor(`.o_fp_canvas_inner #fpe-${t1.uuid}`);
        const start = [t1.left, t2.left];

        store.selectElementsByUuid([t1.uuid, t2.uuid]);
        await animationFrame();
        freezeTime();
        await press("ArrowRight");
        await press("ArrowRight");
        await press("ArrowRight");
        expect([t1.left, t2.left]).toEqual([start[0] + 3, start[1] + 3]);
        await advanceTime(300);

        store.undo();
        expect([t1.left, t2.left]).toEqual(start);
    });

    test("library decors are drawn with their colors in the editor", async () => {
        onRpc(
            "/pos_restaurant/static/floor_plan/armchair.svg",
            () =>
                new Response(
                    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 110 90"><rect width="96" height="77" style="fill:var(--fp-fabric,#cdb79b)"/></svg>'
                )
        );
        await setupPosEnv();
        const store = getService("pos_floor_plan");
        store.startEditMode();
        const armchair = store.addDecor("image", { name: "armchair.svg", width: 110, height: 90 });
        await loadSvgAsset(armchair.url);
        await mountWithCleanup(FloorScreen);
        await waitFor(`#fpe-${armchair.uuid}`);
        const image = queryAll(`#fpe-${armchair.uuid}`)[0].style.backgroundImage;
        expect(image).toInclude("data:image/svg+xml,");
        expect(decodeURIComponent(image)).toInclude("fill:#cdb79b");
        store.updateElement(armchair.uuid, { colors: { fabric: "#123456" } });
        await animationFrame();
        expect(
            decodeURIComponent(queryAll(`#fpe-${armchair.uuid}`)[0].style.backgroundImage)
        ).toInclude("fill:#123456");
    });

    test.tags("desktop");
    test("a drag inside a wall draws a marquee", async () => {
        await setupPosEnv();
        const store = getService("pos_floor_plan");
        store.startEditMode();
        const [t1] = getTables(store);
        const wall = store.addDecor("rect", {
            onlyBorder: true,
            borderWidth: 2,
            borderColor: "black",
            left: t1.left - 60,
            top: t1.top - 60,
            width: 600,
            height: 400,
        });
        await mountWithCleanup(FloorScreen);
        await waitFor(`.o_fp_canvas_inner #fpe-${wall.uuid}`);
        store.selectElementsByUuid(store.getAllFloorElements().map((el) => el.uuid));
        await animationFrame();
        const { moveTo, drop } = await drag(`#fpe-${wall.uuid}`, {
            position: { x: 40, y: 40 },
            relative: true,
        });
        await moveTo(`#fpe-${wall.uuid}`, { position: { x: 70, y: 70 }, relative: true });
        await drop();
        await animationFrame();
        expect(store.selectedElementUuids).toEqual([t1.uuid]);
        expect([wall.left, wall.top]).toEqual([t1.left - 60, t1.top - 60]);
    });
});
