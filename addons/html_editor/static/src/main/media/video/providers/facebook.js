import { AbstractThirdPartyVideo } from "@html_editor/main/media/video/abstract_third_party_video";
import { encodeOptionsToParams } from "@html_editor/main/media/video/utils";

export class Facebook extends AbstractThirdPartyVideo {
    static id = "facebook";
    static name = "Facebook";
    static urlMatcher =
        /^(?:https?:\/\/)?(?:www\.)?facebook\.com(?:\/(?:[^/]+\/)?videos\/|\/watch\/?\?v=|(?:\/username)?\/reel\/|\/plugins\/video\.php\?[^ ]*?href=.*?(?:videos|reel)%2f)(?<id>\d+)(\/|%2f)?(?:&\S*)?$/i;

    static optionsConfig = {
        startFrom: { default: 0, type: Number, params: ["t"] },
        autoplay: { default: false, type: Boolean, params: ["autoplay"] },
        hideFullscreen: {
            default: false,
            type: Boolean,
            params: ["allowfullscreen"],
            reversed: true,
        },
        isVertical: { default: false, type: Boolean },
    };

    /**
     * Returns the embed url for a facebook video.
     *
     * @param {string} videoId
     * @param {Object} options
     * @return {string} url
     */
    static getEmbedUrl(videoId, options = {}) {
        const encodedUrl = encodeURIComponent(
            `https://www.facebook.com/username/videos/${videoId}/`
        );
        const params = encodeOptionsToParams(options, Facebook.optionsConfig);
        return `https://facebook.com/plugins/video.php?href=${encodedUrl}${
            params ? "&" + params : ""
        }`;
    }
}
