import { describe, expect, test } from "@odoo/hoot";
import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";
import { manuallyDispatchProgrammaticEvent, waitFor } from "@odoo/hoot-dom";
import { mockMatchMedia } from "@odoo/hoot-mock";
import { patch } from "@web/core/utils/patch";

describe.current.tags("interaction_dev");
setupInteractionWhiteList("website.background_video");

// Cookies approval is required so that the video is not actually loaded.
const getTemplate = (videoSrc) => `
    <section class="o_background_video" data-bg-video-src="${videoSrc}" data-need-cookies-approval="true">
        <div class="container">Content</div>
    </section>
`;

test("background video: vimeo videos are not tracked and do not pause each other", async () => {
    mockMatchMedia({ "prefers-reduced-motion": "no-preference" });
    const videoSrc =
        "https://player.vimeo.com/video/395399735?autoplay=1&amp;controls=0&amp;loop=1&amp;muted=1";
    const { core } = await startInteractions(getTemplate(videoSrc));
    const url = new URL(core.interactions[0].interaction.videoSrc);
    expect(url.searchParams.get("dnt")).toBe("1");
    expect(url.searchParams.get("autopause")).toBe("0");
    expect(url.searchParams.get("autoplay")).toBe("1");
    expect(url.searchParams.get("loop")).toBe("1");
    // The saved source is left untouched.
    expect(".o_background_video").toHaveAttribute(
        "data-bg-video-src",
        "https://player.vimeo.com/video/395399735?autoplay=1&controls=0&loop=1&muted=1"
    );
});

test("background video: the privacy hash of unlisted vimeo videos is fixed", async () => {
    const videoSrc =
        "https://player.vimeo.com/video/795669787/0763fdb816?autoplay=1&amp;loop=1&amp;muted=1";
    const { core } = await startInteractions(getTemplate(videoSrc));
    const url = new URL(core.interactions[0].interaction.videoSrc);
    expect(url.pathname).toBe("/video/795669787");
    expect(url.searchParams.get("h")).toBe("0763fdb816");
    expect(url.searchParams.get("dnt")).toBe("1");
    expect(url.searchParams.get("autopause")).toBe("0");
});

test("background video: other videos are left untouched", async () => {
    mockMatchMedia({ "prefers-reduced-motion": "no-preference" });
    const videoSrc = "https://www.youtube.com/embed/G8b4UZIcTfg?autoplay=1&amp;mute=1";
    const { core } = await startInteractions(getTemplate(videoSrc));
    expect(core.interactions[0].interaction.videoSrc).toBe(
        "https://www.youtube.com/embed/G8b4UZIcTfg?autoplay=1&mute=1"
    );
});

for (const reducedMotion of [false, true]) {
    test(`native background video with reduced motion ${reducedMotion}`, async () => {
        mockMatchMedia({ "prefers-reduced-motion": reducedMotion ? "reduce" : "no-preference" });
        await startInteractions(`
            <section class="o_background_video" data-bg-video-src="/test-video.mp4" data-bg-video-is-file="true"></section>
        `);

        const videoEl = await waitFor(".o_bg_video_file");
        expect(videoEl).toHaveAttribute("src", "/test-video.mp4");
        expect(videoEl.autoplay).toBe(!reducedMotion);
        expect(videoEl.preload).toBe("auto");
        expect(videoEl).toHaveClass("show");
        expect(videoEl).toHaveAttribute("muted");
        expect(videoEl).toHaveAttribute("loop");
        await manuallyDispatchProgrammaticEvent(videoEl, "loadeddata");
        expect(".o_bg_video_loading").toHaveCount(0);
    });

    for (const [src, disabledAutoplay] of [
        ["https://www.youtube.com/embed/test-video?autoplay=1&mute=1", "0"],
        ["https://player.vimeo.com/video/123?autoplay=1&muted=1&dnt=1&autopause=0", "0"],
        ["https://player.twitch.tv/?video=123&autoplay=true&muted=true", "false"],
    ]) {
        test(`${
            new URL(src).hostname
        } background video with reduced motion ${reducedMotion}`, async () => {
            mockMatchMedia({
                "prefers-reduced-motion": reducedMotion ? "reduce" : "no-preference",
            });
            // Prevent the YouTube iframe API from being loaded from the network
            patch(window, { YT: {} });
            await startInteractions(`
                <section class="o_background_video" data-bg-video-src="${src}"></section>
            `);

            const iframeEl = await waitFor(".o_bg_video_iframe");
            const originalUrl = new URL(src);
            // The test templates move iframe sources to `data-src`.
            const playerUrl = new URL(iframeEl.dataset.src);
            expect(playerUrl.searchParams.get("autoplay")).toBe(
                reducedMotion ? disabledAutoplay : originalUrl.searchParams.get("autoplay")
            );
            playerUrl.searchParams.delete("autoplay");
            originalUrl.searchParams.delete("autoplay");
            expect(playerUrl.href).toBe(originalUrl.href);
            expect(".o_background_video").toHaveAttribute("data-bg-video-src", src);
        });
    }
}
