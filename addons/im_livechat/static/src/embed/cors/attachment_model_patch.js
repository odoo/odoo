import { Attachment } from "@mail/core/common/attachment_model";
import { patch } from "@web/core/utils/patch";

patch(Attachment.prototype, {
    get urlQueryParams() {
        if (!this._isCorsWebContent) {
            return super.urlQueryParams;
        }
        return { ...super.urlQueryParams, guest_token: this.store.guest_token };
    },
    get urlRoute() {
        if (!this._isCorsWebContent) {
            return super.urlRoute;
        }
        // From another website, /web/content cannot be read: serve the file
        // through a CORS-allowed route.
        return `/im_livechat/cors/web_content/${this.id}`;
    },
    get _isCorsWebContent() {
        if (this.isImage) {
            // images use /web/image, not /web/content
            return false;
        }
        // files being uploaded use a local temporary URL
        return !this.uploading && !this.tmpUrl;
    },
});
