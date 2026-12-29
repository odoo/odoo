import { AbstractThirdPartyVideo } from "@html_editor/main/media/video/abstract_third_party_video";
import { encodeOptionsToParams, BooleanInt } from "@html_editor/main/media/video/utils";

export class Loom extends AbstractThirdPartyVideo {
    static id = "loom";
    static name = "Loom";

    static urlMatcher =
        /^https:\/\/(?:www\.)?loom\.com\/(?:embed|share)\/(?<id>[0-9a-z]+)\\?(?:[?&]([0-9a-zA-Z_]+)=([0-9a-zA-Z_-]+))*$/i;

    static optionsConfig = {
        startFrom: { default: 0, type: Number, params: ["t"] },
        autoplay: { default: false, type: BooleanInt, params: ["autoplay"] },
        muted: { default: false, type: BooleanInt, params: ["muted"] },
        hideControls: {
            default: false,
            type: Boolean,
            params: ["hideEmbedTopBar"],
            linkedParams: ["hide_share", "hide_title", "hide_owner", "hide_speed"],
        },
        isVertical: { default: false, type: Boolean },
    };
    /**
     * @override
     * @param {URL} url
     */
    static getCustomUrlOptions(url) {
        // Loom hides the top bar whatever the value, e.g. the "hideEmbedTopBar=0"
        // saved by older versions.
        return { hideControls: url.searchParams.has("hideEmbedTopBar") };
    }
    /**
     * Returns the embed url for a loom video.
     *
     * @param {string} videoId
     * @param {Object} options
     * @return {string} url
     */
    static getEmbedUrl(videoId, options = {}) {
        const params = encodeOptionsToParams(options, Loom.optionsConfig);
        return `https://www.loom.com/embed/${videoId}${params ? "?" + params : ""}`;
    }

    /**
     * Returns the oEmbed url of a loom video, used to fetch its title.
     *
     * @param {string} videoId
     * @return {string} url
     */
    static getTitleApiUrl(videoId) {
        const shareUrl = encodeURIComponent(`https://www.loom.com/share/${videoId}`);
        return `https://www.loom.com/v1/oembed?url=${shareUrl}`;
    }

    /**
     * Returns the thumbnail url for a loom video via the oEmbed API.
     *
     * @param {string} videoId
     * @return {Promise<string>} url
     */
    static async getThumbnailUrl(videoId) {
        try {
            const response = await fetch(this.getTitleApiUrl(videoId));
            if (!response.ok) {
                return "";
            }
            const data = await response.json();
            return data.thumbnail_url || "";
        } catch {
            return "";
        }
    }
}
