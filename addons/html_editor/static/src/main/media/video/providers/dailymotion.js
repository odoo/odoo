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

    /**
     * Example urls are used to test that the urlMatcher regular expression
     * correctly identifies valid video urls and extracts the video ID.
     * Every urls in this object should be parsable by the urlMatcher.
     *
     * The `base` Url is also used in media dialog unit tests.
     *
     * @see /addons/html_editor/static/tests/media/*.test.js
     * */
    static exampleUrls = {
        base: "https://www.dailymotion.com/video/x7svr6t",
        extra: "https://www.dailymotion.com/video/x2jvvep_hakan-yukur-klip_sport",
        embed: "https://geo.dailymotion.com/player.html?video=x7svr6t",
        minified: "dai.ly/x7svr6t",
        playlist: "https://www.dailymotion.com/playlist/plylist",
        shortPlaylist: "https://www.dailymotion.com/playlist/x2",
        embedPlaylist: "https://geo.dailymotion.com/player.html?playlist=plylist",
        videoInPlaylist: "https://geo.dailymotion.com/player.html?video=x7svr6t&playlist=plylist",
        embedCustomPlayer: "https://geo.dailymotion.com/player/playerId.html?video=x7svr6t",
        params: "https://www.dailymotion.com/video/x7svr6t?startTime=62",
        embedParams: "https://geo.dailymotion.com/player.html?video=x7svr6t&startTime=62",
        // This is the old embed url of dailymotion,
        // we keep supporting it for backward compatibility reasons,
        // but it should not be used anymore.
        dailymotion_old_embed: "https://www.dailymotion.com/embed/video/x578has?autoplay=1",
    };
}
