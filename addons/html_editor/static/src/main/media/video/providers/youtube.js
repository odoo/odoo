import { AbstractThirdPartyVideo } from "@html_editor/main/media/video/abstract_third_party_video";
import { encodeOptionsToParams, BooleanInt } from "@html_editor/main/media/video/utils";

export class Youtube extends AbstractThirdPartyVideo {
    static id = "youtube";
    static name = "YouTube";

    static urlMatcher =
        /^(?:https?:\/\/)?(?:www\.|m\.)?(?:(?:youtu\.be\/|youtube(-nocookie)?\.com\/(?:embed\/(?!videoseries)|v\/|shorts\/|live\/|watch\?v=|watch\?.+&v=))(?<id>(?:\w|-){11})|youtube(?:-nocookie)?\.com\/(?:playlist|embed\/videoseries)\?(?:\S*&)?list=[\w-]+)\S*$/i;

    static optionsConfig = {
        startFrom: { default: 0, type: Number, params: ["start", "t"] },
        autoplay: { default: false, type: BooleanInt, params: ["autoplay"] },
        muted: { default: false, type: BooleanInt, params: ["mute"] },
        loop: { default: false, type: BooleanInt, params: ["loop"] },
        hideControls: { default: false, type: BooleanInt, params: ["controls"], reversed: true },
        hideFullscreen: { default: false, type: BooleanInt, params: ["fs"], reversed: true },
        isVertical: { default: false, type: Boolean },
        noCookie: { default: false, type: Boolean },
        playlist: { default: "", type: String, linkedParams: ["playlist"] },
        list: { default: "", type: String, params: ["list"] },
        enableJsApi: { default: false, type: BooleanInt, params: ["enablejsapi"] },
        showRelatedVideos: { default: true, type: BooleanInt, params: ["rel"] },
    };
    /**
     * Returns the embed url for a YouTube video.
     *
     * @param {string} videoId
     * @param {Object} options
     * @return {string} url
     */
    static getEmbedUrl(videoId, options = {}) {
        const noCookie = options.noCookie ? "-nocookie" : "";
        if (options.loop) {
            options.playlist = videoId;
        }
        const params = encodeOptionsToParams(options, Youtube.optionsConfig);
        // "videoseries" is the embed path of a playlist without a video.
        return `https://www.youtube${noCookie}.com/embed/${videoId || "videoseries"}${
            params ? "?" + params : ""
        }`;
    }
    /**
     * Returns the url for the thumbnail image of the video.
     *
     * @param {string} videoId
     * @return {string} url
     */
    static getThumbnailUrl(videoId) {
        return videoId && `https://img.youtube.com/vi/${videoId}/0.jpg`;
    }
    /**
     * Returns the url for the poster image of the video, its thumbnail if the
     * video has no high resolution image.
     *
     * @param {string} videoId
     * @return {Promise<string>} url
     */
    static async getPosterUrl(videoId) {
        const imgEl = Object.assign(new Image(), {
            src: `https://img.youtube.com/vi/${videoId}/maxresdefault.jpg`,
        });
        await imgEl.decode().catch(() => {});
        return imgEl.naturalWidth >= 640 ? imgEl.src : super.getPosterUrl(videoId);
    }
    static playback = {
        subscription: JSON.stringify({ event: "listening" }),
        isPlaying: (message) => message.info?.playerState === 1,
    };
    /**
     * @override
     * @param {URL} url
     * @param {RegExpExecArray} urlMatch
     */
    static getCustomUrlOptions(url, urlMatch) {
        return {
            noCookie: url.hostname.includes("youtube-nocookie"),
            enableJsApi: true, // Always enable js api.
            showRelatedVideos: false, // Always disable related videos.
            // A private or deleted playlist (e.g. "list=WL") makes the video unavailable.
            ...(urlMatch.groups.id && { list: "" }),
        };
    }

    /**
     * Returns the oEmbed url of a YouTube video, used to fetch its title.
     *
     * @param {string} videoId
     * @return {string} url
     */
    static getTitleApiUrl(videoId) {
        const videoUrl = encodeURIComponent(`https://www.youtube.com/watch?v=${videoId}`);
        return `https://www.youtube.com/oembed?format=json&url=${videoUrl}`;
    }
}
