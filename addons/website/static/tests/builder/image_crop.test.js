import { expect, test } from "@odoo/hoot";
import { press, queryOne, waitFor, waitForNone } from "@odoo/hoot-dom";
import { contains, patchWithCleanup, preloadBundle } from "@web/../tests/web_test_helpers";
import { ImageCrop } from "@html_editor/main/media/image_crop";
import { defineWebsiteModels, setupWebsiteBuilder } from "./website_helpers";
import { testImg } from "./image_test_helpers";
import { loadImageDataURL } from "@html_editor/utils/image_processing";
import { Deferred } from "@web/core/utils/concurrency";

defineWebsiteModels();
preloadBundle("html_editor.assets_image_cropper");

test("Image cropper Enter saves and Escape closes in website builder", async () => {
    const superShow = ImageCrop.prototype.show;
    let resolveCropperReady;
    const waitCropperReady = () =>
        new Promise((resolve) => {
            resolveCropperReady = resolve;
        });
    patchWithCleanup(ImageCrop.prototype, {
        async show(...args) {
            const res = await superShow.apply(this, args);
            resolveCropperReady?.();
            return res;
        },
    });

    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `<div class="test-options-target">${testImg}</div>`
    );
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    const openCropper = async () => {
        const ready = waitCropperReady();
        await contains("[data-label='Transform'] [data-action-id='cropImage']").click();
        await waitFor(".o_we_crop_widget", { timeout: 1000 });
        await ready;
    };

    await openCropper();
    await press("Enter");
    await waitForNone(".o_we_crop_widget", { timeout: 1000 });

    await openCropper();
    await press("Escape");
    await waitForNone(".o_we_crop_widget", { timeout: 1000 });
});

test("Flipping an image is applied even if the result is heavier", async () => {
    const cropperReady = new Deferred();
    patchWithCleanup(ImageCrop.prototype, {
        async show() {
            await super.show(...arguments);
            cropperReady.resolve();
        },
    });
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `<div class="test-options-target">${testImg}</div>`
    );
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();
    await contains("[data-label='Transform'] [data-action-id='cropImage']").click();
    await cropperReady;
    await contains(".o_we_crop_widget button[title='Flip Horizontal']").click();
    await contains(".o_we_crop_widget button:contains(Apply)").click();
    await waitSidebarUpdated();

    const img = queryOne(":iframe .test-options-target img");
    expect(img).toHaveAttribute("data-scale-x", "-1");
    expect(img).not.toHaveAttribute("src", await loadImageDataURL(img.dataset.originalSrc));
});

test("Rotating an image by 180 degrees is applied even if the result is heavier", async () => {
    const cropperReady = new Deferred();
    patchWithCleanup(ImageCrop.prototype, {
        async show() {
            await super.show(...arguments);
            cropperReady.resolve();
        },
    });
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `<div class="test-options-target">${testImg}</div>`
    );
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();
    await contains("[data-label='Transform'] [data-action-id='cropImage']").click();
    await cropperReady;
    await contains(".o_we_crop_widget button[title='Rotate Right']").click();
    await contains(".o_we_crop_widget button[title='Rotate Right']").click();
    await contains(".o_we_crop_widget button:contains(Apply)").click();
    await waitSidebarUpdated();

    const img = queryOne(":iframe .test-options-target img");
    expect(img).toHaveAttribute("data-rotate", "180");
    expect(img).not.toHaveAttribute("src", await loadImageDataURL(img.dataset.originalSrc));
});
