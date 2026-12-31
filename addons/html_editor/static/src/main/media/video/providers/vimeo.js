import { AbstractThirdPartyVideo } from "@html_editor/main/media/video/abstract_third_party_video";
import { encodeOptionsToParams, BooleanInt } from "@html_editor/main/media/video/utils";

export class Vimeo extends AbstractThirdPartyVideo {
    static id = "vimeo";
    static name = "Vimeo";

    static urlMatcher =
        /^(?:(?:https?:)?\/\/)?(?:player\.)?vimeo\.com\/(?:(?:showcase|album)\/(?<playlist>\d+)|(?:video\/|channels\/\w+\/|groups\/\w+\/videos\/)?(?<id>\d+))(?:\/(?<hash>[\da-f]+))?(?:[/?#]\S*)?$/i;

    static optionsConfig = {
        startFrom: { default: 0, type: Number },
        autoplay: { default: false, type: BooleanInt, params: ["autoplay"] },
        muted: { default: false, type: BooleanInt, params: ["muted"] },
        loop: { default: false, type: BooleanInt, params: ["loop"] },
        hideControls: { default: false, type: BooleanInt, params: ["controls"], reversed: true },
        hideFullscreen: {
            default: false,
            type: BooleanInt,
            params: ["fullscreen"],
            reversed: true,
        },
        isVertical: { default: false, type: Boolean },
        // Privacy hash of unlisted videos.
        hash: { default: "", type: String, params: ["h"] },
    };
    /**
     * Returns the embed url for a vimeo video.
     *
     * @param {string} videoId
     * @param {Object} options
     * @return {string} url
     */
    static getEmbedUrl(videoId, options = {}) {
        let params = encodeOptionsToParams(options, Vimeo.optionsConfig);
        // "Do not track" is always enabled.
        params += `${params ? "&" : ""}dnt=1`;
        if (options.autoplay) {
            // Disabling autopause allows several autoplaying videos on a page
            // (e.g. background videos) to play simultaneously.
            params += "&autopause=0";
        }
        if (options.showcase) {
            // A showcase has no start time: "#t=" stops its autoplay.
            return `https://vimeo.com/showcase/${options.showcase}/embed?${params}`;
        }
        let embedUrl = `https://player.vimeo.com/video/${videoId}?${params}`;
        if (options.startFrom) {
            embedUrl += `#t=${options.startFrom}`;
        }
        return embedUrl;
    }
    /**
     * Returns the url for the thumbnail image of the video.
     *
     * @param {string} videoId
     * @param {Object} [options]
     * @return {Promise[string]} url
     */
    static async getThumbnailUrl(videoId, options = {}) {
        const width = options.width ? `&width=${options.width}` : "";
        const apiResponse = await fetch(this.getTitleApiUrl(videoId, options) + width);
        if (!apiResponse.ok) {
            console.warn(
                `Failed to fetch thumbnail for vimeo video ${videoId} with status ${apiResponse.status}`
            );
            return "";
        }
        const data = await apiResponse.json();
        return data.thumbnail_url || "";
    }
    /**
     * Returns the url for the poster image of the video.
     *
     * @param {string} videoId
     * @param {Object} [options]
     * @return {Promise[string]} url
     */
    static getPosterUrl(videoId, options = {}) {
        return this.getThumbnailUrl(videoId, { ...options, width: 1920 });
    }
    static playback = {
        subscription: { method: "addEventListener", value: "timeupdate" },
        isReady: (message) => message.event === "ready",
        isPlaying: (message) => message.event === "timeupdate",
    };
    /**
     * @override
     */
    static getCustomUrlOptions(url, urlMatch) {
        const options = {};
        if (urlMatch.groups.playlist) {
            options.showcase = urlMatch.groups.playlist;
        }
        // The privacy hash of unlisted videos can be part of the path (e.g.
        // `vimeo.com/<id>/<hash>`) instead of the `h` parameter.
        const hash = urlMatch.groups.hash;
        if (hash) {
            options.hash = hash;
        }
        // The start time is not a parameter but part of the fragment, in
        // seconds (e.g. `#t=62` or `#t=62s`) or not (e.g. `#t=1m2s`).
        const time = new URLSearchParams(url.hash.slice(1)).get("t");
        const [, hours = 0, minutes = 0, seconds = 0] =
            time?.match(/^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?$/) || [];
        const startFrom = hours * 3600 + minutes * 60 + Number(seconds);
        if (startFrom) {
            options.startFrom = startFrom;
        }
        return options;
    }

    /**
     * Returns the oEmbed url of a vimeo video, used to fetch its title and its
     * thumbnail.
     *
     * @param {string} videoId
     * @param {Object} [options]
     * @return {string} url
     */
    static getTitleApiUrl(videoId, options = {}) {
        // Unlisted videos can only be found with their privacy hash.
        const videoPath = options.showcase
            ? `showcase/${options.showcase}`
            : [videoId, options.hash].filter(Boolean).join("/");
        const videoUrl = encodeURIComponent(`https://vimeo.com/${videoPath}`);
        return `https://vimeo.com/api/oembed.json?url=${videoUrl}`;
    }
}
