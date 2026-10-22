import { AbstractThirdPartyVideo } from "@html_editor/main/media/video/abstract_third_party_video";
import { encodeOptionsToParams } from "@html_editor/main/media/video/utils";

export class Twitch extends AbstractThirdPartyVideo {
    static id = "twitch";
    static name = "Twitch";

    static urlMatcher =
        /^(?:https?:\/\/)?(?:www\.|player\.|clips\.)?twitch\.tv\/(?:(?:(?:videos\/|embed\?clip=)|\?(?:([0-9a-z]+)=([0-9a-z_\-.]+)&)*video=|[0-9a-z_]{4,25}\/clip\/)(?<id>[0-9a-zA-Z_-]+)|(?:collections\/|\?(?:[0-9a-z]+=[0-9a-z_\-.]+&)*collection=)(?<playlist>[0-9a-zA-Z_-]+))(?:[?&=]([0-9a-z_\-.]+))*$/i;

    static optionsConfig = {
        startFrom: { default: 0, type: Number, params: ["time"] },
        autoplay: { default: true, type: Boolean, params: ["autoplay"] },
        muted: { default: false, type: Boolean, params: ["muted"] },
        isClip: { default: false, type: Boolean },
        isVertical: { default: false, type: Boolean },
        collection: { default: "", type: String, params: ["collection"] },
    };

    /**
     * Returns the embed url for a Twitch video or clip.
     *
     * @param {string} videoId
     * @param {Object} options
     * @return {string} url
     */
    static getEmbedUrl(videoId, options = {}) {
        const isClip = options.isClip;
        const params = encodeOptionsToParams(options, Twitch.optionsConfig);
        const parentDomain = window.location.hostname;
        let embedUrl = "";
        if (isClip) {
            embedUrl = `https://clips.twitch.tv/embed?clip=${videoId}&`;
        } else if (videoId) {
            embedUrl = `https://player.twitch.tv/?video=${videoId}&`;
        } else {
            // A collection without a video is only given by the "collection" parameter.
            embedUrl = `https://player.twitch.tv/?`;
        }
        embedUrl += `parent=${parentDomain}${params ? "&" + params : ""}`;
        return embedUrl;
    }

    /**
     * @override
     * @param {URL} url
     * @param {RegExpExecArray} urlMatch
     */
    static getCustomUrlOptions(url, urlMatch) {
        return {
            // e.g. "clips.twitch.tv/EmbedId" or "twitch.tv/channel/clip/ClipId"
            isClip: url.hostname.includes("clip") || url.pathname.includes("/clip/"),
            ...(urlMatch.groups.playlist && { collection: urlMatch.groups.playlist }),
        };
    }
}
