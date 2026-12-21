import { after, describe, expect, test } from "@odoo/hoot";
import {
    click,
    hover,
    keyDown,
    keyUp,
    manuallyDispatchProgrammaticEvent,
    pointerDown,
    pointerUp,
    queryAll,
    queryOne,
    queryRect,
    scroll,
} from "@odoo/hoot-dom";
import { advanceTime, animationFrame, mockMatchMedia } from "@odoo/hoot-mock";
import { Component, xml } from "@odoo/owl";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { usePopover } from "@web/core/popover/popover_hook";

describe.current.tags("desktop");

test("a component gives its own look to the scrollbar of what it scrolls", async () => {
    class Scroller extends Component {
        static template = xml`
            <div class="o_scroller overflow-auto"
                 style="width: 200px; height: 100px; scrollbar-width: none; --o-scrollbar: overlay; --o-scrollbar-size: 6px; --o-scrollbar-thumb-width: 2px; --o-scrollbar-thumb-color: rgb(255, 0, 0);">
                <div style="height: 1000px;"/>
            </div>`;
    }

    mockMatchMedia({ hover: "hover" });
    await mountWithCleanup(Scroller);
    await scroll(".o_scroller", { y: 450 });
    await animationFrame();

    const scrollerRect = queryRect(".o_scroller");
    const track = queryOne(".o_overlay_scrollbars.o_visible .o_overlay_scrollbar_y", {
        root: document.body,
    });
    const trackRect = queryRect(track);
    expect(trackRect.right).toBe(scrollerRect.right);
    expect(trackRect.width).toBe(6, { message: "--o-scrollbar-size sets the track" });
    expect(trackRect.height).toBe(100);

    const thumb = queryOne(".o_overlay_scrollbar_thumb", { root: track });
    const thumbRect = queryRect(thumb);
    expect(thumbRect.width).toBe(2, { message: "--o-scrollbar-thumb-width sets the thumb" });
    expect(thumbRect.right).toBe(trackRect.right - 2, { message: "along the edge of its track" });
    expect(thumbRect.top - trackRect.top).toBe(38, { message: "halfway, as the content" });
    expect(thumb).toHaveStyle({ backgroundColor: "rgb(255, 0, 0)" });
});

test("a popover closes when the scrollbar of something else than its content is pressed", async () => {
    class Content extends Component {
        static template = xml`
            <div class="o_scroller overflow-auto"
                 style="width: 200px; height: 100px; scrollbar-width: none; --o-scrollbar: overlay;">
                <div style="height: 1000px;"/>
            </div>`;
    }
    class Opener extends Component {
        static template = xml`
            <div class="d-flex align-items-start">
                <button class="o_opener" t-on-click="this.open">Open</button>
                <div class="o_outside overflow-auto"
                     style="margin-left: 300px; width: 200px; height: 100px; scrollbar-width: none; --o-scrollbar: overlay;">
                    <div style="height: 1000px;"/>
                </div>
            </div>`;
        popover = usePopover(Content);
        open(ev) {
            this.popover.open(ev.currentTarget);
        }
    }

    mockMatchMedia({ hover: "hover" });
    await mountWithCleanup(Opener);
    await click(".o_opener");
    await animationFrame();
    await scroll(".o_scroller", { y: 1 });
    await animationFrame();

    const track = queryOne(".o_overlay_scrollbars.o_visible .o_overlay_scrollbar_y", {
        root: document.body,
    });
    await click(track, { position: "bottom" });
    await animationFrame();
    expect(".o_scroller").not.toHaveProperty("scrollTop", 1);
    expect(".o_popover").toHaveCount(1, { message: "its own content was scrolled" });

    await scroll(".o_outside", { y: 1 });
    await animationFrame();
    const outside = queryRect(".o_outside");
    const outsideTrack = document
        .elementsFromPoint(outside.right - 1, outside.top + 1)
        .find((el) => el.matches(".o_overlay_scrollbar_track"));
    await click(outsideTrack, { position: "bottom" });
    await animationFrame();
    expect(".o_outside").not.toHaveProperty("scrollTop", 1);
    expect(".o_popover").toHaveCount(0);
});

test("a press on the track of a scrollbar pages toward the pointer, or jumps there with Shift", async () => {
    class Scroller extends Component {
        static template = xml`
            <div class="o_scroller overflow-auto"
                 style="width: 200px; height: 80px; scrollbar-width: none; --o-scrollbar: overlay;">
                <div style="height: 1000px;"/>
            </div>`;
    }

    mockMatchMedia({ hover: "hover" });
    await mountWithCleanup(Scroller);
    await hover(".o_scroller");
    await animationFrame();
    const track = queryOne(".o_overlay_scrollbars.o_visible .o_overlay_scrollbar_y", {
        root: document.body,
    });

    await pointerDown(track);
    expect(".o_scroller").toHaveProperty("scrollTop", 70, { message: "a page, of 7/8 of the view" });
    await advanceTime(1000);
    await animationFrame();
    const trackRect = queryRect(track);
    const thumbRect = queryRect(queryOne(".o_overlay_scrollbar_thumb", { root: track }));
    expect(thumbRect.top).toBeLessThan(trackRect.top + trackRect.height / 2);
    expect(thumbRect.bottom).toBeGreaterThan(trackRect.top + trackRect.height / 2, {
        message: "held, it pages until the thumb is under the pointer",
    });

    await hover(track, { position: "bottom" });
    await advanceTime(1000);
    expect(".o_scroller").toHaveProperty("scrollTop", 920, { message: "it follows the pointer" });
    await pointerUp(track);

    await keyDown("Shift");
    await click(track, { position: "top" });
    await keyUp("Shift");
    expect(".o_scroller").toHaveProperty("scrollTop", 0);
});

test("a scrollbar shows only where what it scrolls does", async () => {
    class Area extends Component {
        static template = xml`
            <div class="position-relative">
                <div class="overflow-auto" style="height: 50px;">
                    <div class="o_list overflow-auto"
                         style="width: 200px; height: 100px; scrollbar-width: none; --o-scrollbar: overlay;">
                        <div style="height: 1000px;"/>
                    </div>
                    <div class="o_menu overflow-auto position-absolute top-0 end-0"
                         style="width: 200px; height: 100px; scrollbar-width: none; --o-scrollbar: overlay;">
                        <div style="height: 1000px;"/>
                    </div>
                </div>
                <div class="o_cover position-absolute end-0 bg-white"
                     style="top: 60px; width: 100px; height: 20px;"/>
                <div class="o_grip position-absolute end-0"
                     style="top: 20px; width: 100px; height: 20px;"/>
            </div>`;
    }
    const hasScrollbarAt = (x, y) =>
        document.elementsFromPoint(x, y).some((el) => el.matches(".o_overlay_scrollbar_track"));

    mockMatchMedia({ hover: "hover" });
    await mountWithCleanup(Area);
    await scroll(".o_list", { y: 1 });
    await scroll(".o_menu", { y: 1 });
    await animationFrame();

    const list = queryRect(".o_list");
    expect(hasScrollbarAt(list.right - 1, list.top + 1)).toBe(true);
    expect(hasScrollbarAt(list.right - 1, list.bottom - 1)).toBe(false, {
        message: "the area cuts the list, and its scrollbar along",
    });
    const menu = queryRect(".o_menu");
    expect(hasScrollbarAt(menu.right - 1, menu.bottom - 1)).toBe(true, {
        message: "a menu sticks out of the area, and its scrollbar along",
    });
    expect(hasScrollbarAt(menu.right - 1, menu.top + 70)).toBe(false, {
        message: "a popover covers the menu, and its scrollbar along",
    });
    expect(hasScrollbarAt(menu.right - 1, menu.top + 30)).toBe(true, {
        message: "a transparent grip lets the scrollbar of the menu show, as a native one",
    });
});

test("scrollbars are drawn for a mouse or a pen, but not in a contrast theme", async () => {
    class Scroller extends Component {
        static template = xml`
            <div class="o_scroller overflow-auto"
                 style="width: 200px; height: 100px; scrollbar-width: none; --o-scrollbar: overlay;">
                <div style="height: 1000px;"/>
            </div>`;
    }
    const getScrollbars = () =>
        queryAll(".o_overlay_scrollbars.o_visible", { root: document.body });
    const fadeOut = async () => {
        await advanceTime(2000);
        await animationFrame();
        expect(getScrollbars()).toHaveLength(0);
    };

    mockMatchMedia({ hover: "none", pointer: "coarse" });
    await mountWithCleanup(Scroller);
    await scroll(".o_scroller", { y: 100 });
    await animationFrame();
    expect(getScrollbars()).toHaveLength(0, { message: "a touch screen has its own scrollbars" });

    mockMatchMedia({ hover: "hover", pointer: "fine" });
    await scroll(".o_scroller", { y: 200 });
    await animationFrame();
    expect(getScrollbars()).toHaveLength(1, { message: "a mouse was plugged in" });
    expect(queryOne(".o_overlay_scrollbar_layer", { root: document.body })).toHaveAttribute(
        "aria-hidden",
        "true",
        { message: "screen readers leave them aside, as native scrollbars" }
    );

    await fadeOut();
    await manuallyDispatchProgrammaticEvent(queryOne(".o_scroller"), "pointermove", {
        pointerType: "pen",
    });
    await animationFrame();
    expect(getScrollbars()).toHaveLength(1, { message: "a pen hovers as a mouse does" });

    await fadeOut();
    mockMatchMedia({ "forced-colors": "active" });
    after(() => mockMatchMedia({ "forced-colors": "none" }));
    await scroll(".o_scroller", { y: 300 });
    await animationFrame();
    expect(getScrollbars()).toHaveLength(0, {
        message: "a contrast theme draws native scrollbars in its own colors",
    });
});

test("a scrollbar shows in an element put fullscreen", async () => {
    class Viewer extends Component {
        static template = xml`
            <div class="o_fullscreen">
                <div class="o_scroller overflow-auto"
                     style="width: 200px; height: 100px; scrollbar-width: none; --o-scrollbar: overlay;">
                    <div style="height: 1000px;"/>
                </div>
            </div>`;
    }

    mockMatchMedia({ hover: "hover" });
    await mountWithCleanup(Viewer);
    const fullscreen = queryOne(".o_fullscreen");
    Object.defineProperty(document, "fullscreenElement", {
        configurable: true,
        get: () => fullscreen,
    });
    after(() => delete document.fullscreenElement);
    await scroll(".o_scroller", { y: 1 });
    await animationFrame();
    const track = queryOne(".o_overlay_scrollbars.o_visible .o_overlay_scrollbar_y", {
        root: document.body,
    });
    expect(track.closest(".o_overlay_scrollbar_layer").parentElement).toBe(fullscreen, {
        message: "nothing out of the fullscreen element shows",
    });
});
