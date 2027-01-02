import { describe, expect, test } from "@odoo/hoot";

import { generateImageVariants } from "@web/core/utils/image_library";

describe.current.tags("headless");

test("JPEG variants have a white background where the image is transparent", async () => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 8;
    const [{ images }] = await generateImageVariants({
        source: { data: canvas.toDataURL("image/png").split(",")[1], mimetype: "image/png" },
        name: "transparent.png",
    });
    const jpeg = images.find(({ mimetype }) => mimetype === "image/jpeg");
    const image = document.createElement("img");
    image.src = `data:image/jpeg;base64,${jpeg.raw}`;
    await image.decode();
    const ctx = canvas.getContext("2d");
    ctx.drawImage(image, 0, 0);
    expect(ctx.getImageData(0, 0, 1, 1).data).toEqual(new Uint8ClampedArray([255, 255, 255, 255]));
});
