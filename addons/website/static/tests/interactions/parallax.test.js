import { startInteractions, setupInteractionWhiteList } from "@web/../tests/public/helpers";

import { describe, expect, getFixture, test } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-mock";
import { manuallyDispatchProgrammaticEvent, queryOne, queryRect, scroll } from "@odoo/hoot-dom";

setupInteractionWhiteList("website.parallax");

describe.current.tags("interaction_dev");

const getTemplate = function (options = {}) {
    const speed = options.speed || 0;
    const height = options.height || 1000;
    const parallaxType = options.parallaxType ? `data-parallax-type="${options.parallaxType}"` : "";
    return `
        <section style="height: ${height}px; background-color: #CCCCFF;"></section>
        <section class="parallax" data-scroll-background-ratio="${speed}" ${parallaxType} style="min-height: 100px; z-index: -1000;">
            <span class="s_parallax_bg_wrap">
                <div class="s_parallax_bg" style="background-color: #CCFFCC; height: 500px; overflow: hidden;"></div>
            </span>
        </section>
        <section style="height: ${height}px; background-color: #FFCCCC;"></section>
    `;
};

const simulateScrolls = async function (fixture) {
    fixture.style.overflow = "scroll";
    const spacings = [];
    for (const target of [0, 1000, 1200]) {
        await scroll(fixture, { y: target });
        await manuallyDispatchProgrammaticEvent(document, "scroll");
        await scroll(fixture, { y: target + 1 });
        await manuallyDispatchProgrammaticEvent(document, "scroll");
        const spacing = queryRect(".s_parallax_bg").bottom - queryRect("section:first").bottom;
        spacings.push(spacing);
    }
    return spacings;
};

test("parallax is started when there is an element .parallax", async () => {
    const { core } = await startInteractions(getTemplate());
    expect(core.interactions).toHaveLength(1);
});

test("s_parallax_bg style is correctly applied on start (on rebuild)", async () => {
    await startInteractions(getTemplate({ speed: -2.5, height: 500 }));
    getFixture().style.overflow = "scroll";
    const bg = queryOne(".s_parallax_bg");
    expect(bg.style.top).not.toBe("");
    expect(bg.style.bottom).not.toBe("");
    expect(bg.style.transform).not.toBe("");
});

test("s_parallax_bg is scaled on start with the zoom in effect", async () => {
    await startInteractions(getTemplate({ speed: 0.5, height: 500, parallaxType: "zoomIn" }));
    expect(queryOne(".s_parallax_bg").style.transform).toMatch(/^scale\(/);
});

test("[scroll down] s_parallax_bg move up when the speed is positive", async () => {
    await startInteractions(getTemplate({ speed: 2.5 }));
    const spacings = await simulateScrolls(getFixture());
    for (let i = 0; i < spacings.length - 1; i++) {
        expect(spacings[i] > spacings[i + 1]).toBe(true);
    }
});

test("[scroll down] s_parallax_bg move down when the speed is negative", async () => {
    await startInteractions(getTemplate({ speed: -2.5 }));
    const spacings = await simulateScrolls(getFixture());
    for (let i = 0; i < spacings.length - 1; i++) {
        expect(spacings[i] < spacings[i + 1]).toBe(true);
    }
});

test("[scroll down] s_parallax_bg does not move when the speed is 0", async () => {
    await startInteractions(getTemplate({ speed: 0 }));
    const spacings = await simulateScrolls(getFixture());
    for (let i = 0; i < spacings.length - 1; i++) {
        expect(Math.round(spacings[i] - spacings[i + 1])).toBe(0);
    }
});

test("[scroll down] s_parallax_bg does not move when the speed is 1", async () => {
    await startInteractions(getTemplate({ speed: 1 }));
    const spacings = await simulateScrolls(getFixture());
    for (let i = 0; i < spacings.length - 1; i++) {
        expect(Math.round(spacings[i] - spacings[i + 1])).toBe(0);
    }
});

test("parallax on carousel-item uses parent height", async () => {
    const { core } = await startInteractions(`
        <div class="carousel-inner" style="height: 600px; display: block;">
            <div class="carousel-item parallax" data-scroll-background-ratio="2" style="height: 0px; display: block;">
                <div class="s_parallax_bg" style="height: 500px;"></div>
            </div>
        </div>
    `);
    await animationFrame();
    // Verify that the parallaxHeight is set by carousel-inner (600px)
    // instead of carousel-item (0px).
    const parallaxInteraction = core.interactions[0].interaction;
    expect(parallaxInteraction.parallaxHeight).toBe(600);
});
