/** Texts drawn on canvases, recorded with their place. */
import { after, describe, expect, getFixture, test } from "@odoo/hoot";
import { tick } from "@odoo/hoot-dom";
import {
    canvasTextAt,
    canvasTexts,
    installCanvasCapture,
    uninstallCanvasCapture,
} from "@test_translation_mode/scan/canvas_texts";
import { makeMarker, makeTermId } from "@test_translation_mode/core/markers";

describe.current.tags("headless");

function makeCanvas() {
    const canvas = document.createElement("canvas");
    canvas.width = 400;
    canvas.height = 100;
    Object.assign(canvas.style, { width: "200px", height: "50px", display: "block" });
    getFixture().append(canvas);
    return canvas;
}

test("marked texts drawn on canvases are recorded, and drawn without markers", async () => {
    installCanvasCapture();
    after(uninstallCanvasCapture);
    const canvas = makeCanvas();
    const ctx = canvas.getContext("2d");
    // Drawn at twice the CSS size, as for high density screens.
    ctx.scale(2, 2);
    ctx.font = "16px sans-serif";
    ctx.textBaseline = "middle";
    const text = makeMarker("web", "Cash received") + "Geld ontvangen";
    expect(ctx.measureText(text).width).toBe(ctx.measureText("Geld ontvangen").width);
    ctx.fillText(text, 100, 25);
    ctx.fillText("Not marked", 10, 10);
    await tick();

    const [drawn] = canvasTexts.get(canvas);
    expect(canvasTexts.get(canvas)).toHaveLength(1);
    expect(drawn.ids).toEqual([makeTermId("web", "Cash received")]);
    const rect = drawn.getBoundingClientRect();
    const canvasRect = canvas.getBoundingClientRect();
    // The box is in CSS pixels, around the alignment point.
    expect(Math.round(rect.left - canvasRect.left)).toBe(100);
    expect(rect.top - canvasRect.top).toBeLessThan(25);
    expect(rect.bottom - canvasRect.top).toBeGreaterThan(25);
    expect(rect.width).toBeGreaterThan(50);
    expect(canvasTextAt(canvas, canvasRect.left + 110, canvasRect.top + 25)).toBe(drawn);
    expect(canvasTextAt(canvas, canvasRect.left + 50, canvasRect.top + 25)).toBe(null);
    expect(drawn.isConnected).toBe(true);

    // Redrawing the same text keeps the same object. Clearing the canvas removes it.
    ctx.clearRect(0, 0, 200, 50);
    ctx.fillText(text, 100, 25);
    await tick();
    expect(canvasTexts.get(canvas)).toEqual([drawn]);
    ctx.clearRect(0, 0, 200, 50);
    await tick();
    expect(canvasTexts.has(canvas)).toBe(false);
    expect(drawn.isConnected).toBe(false);
});
