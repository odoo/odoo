import { AbstractThirdPartyVideo } from "@html_editor/main/media/video/abstract_third_party_video";
import { encodeOptionsToParams } from "@html_editor/main/media/video/utils";

export class Dailymotion extends AbstractThirdPartyVideo {
    static id = "dailymotion";
    static name = "Dailymotion";
    static urlMatcher =
        /^(https?:\/\/)(www\.)?(?:(dailymotion\.com\/(embed\/video\/|embed\/|video\/|hub\/.*#video=)|geo\.dailymotion\.com\/player(?:\/[A-Za-z0-9]+)?\.html\?video=|dai\.ly\/)(?<id>[A-Za-z0-9]{6,7})|(?:dailymotion\.com\/playlist\/|geo\.dailymotion\.com\/player(?:\/[A-Za-z0-9]+)?\.html\?playlist=)(?<playlist>[A-Za-z0-9]{2,7}))(?:[-_][-_a-z]*)?(?:[?&=](?:[0-9a-z]+))*$/i;

    static optionsConfig = {
        startFrom: { default: 0, type: Number, params: ["startTime"] },
        isVertical: { default: false, type: Boolean },
        playlist: { default: "", type: String, params: ["playlist"] },
    };
    /**
     * @override
     * @param {URL} url
     * @param {RegExpExecArray} urlMatch
     */
    static getCustomUrlOptions(url, urlMatch) {
        return {
            // The custom player of an embed url, e.g. "player/playerId.html".
            playerId: url.pathname.match(/^\/player\/([A-Za-z0-9]+)\.html$/)?.[1] || "",
            ...(urlMatch.groups.playlist && { playlist: urlMatch.groups.playlist }),
        };
    }
    /**
     * Returns the embed url for a dailymotion video.
     *
     * @param {string} videoId
     * @param {Object} options
     * @return {string} url
     */
    static getEmbedUrl(videoId, options = {}) {
        const params = encodeOptionsToParams(options, Dailymotion.optionsConfig);
        const player = options.playerId ? `/${options.playerId}` : "";
        // A playlist without a video is only given by the "playlist" parameter.
        const query = videoId ? `video=${videoId}${params ? "&" + params : ""}` : params;
        return `https://geo.dailymotion.com/player${player}.html?${query}`;
    }
    /**
     * Returns the url for the thumbnail image of the video.
     *
     * @param {string} videoId
     * @return {string} url
     */
    static getThumbnailUrl(videoId) {
        return videoId && `https://www.dailymotion.com/thumbnail/video/${videoId}`;
    }

    /**
     * Returns the Data API url of a dailymotion video, used to fetch its title.
     *
     * @param {string} videoId
     * @return {string} url
     */
    static getTitleApiUrl(videoId) {
        return `https://api.dailymotion.com/video/${videoId}?fields=title`;
    }
}
