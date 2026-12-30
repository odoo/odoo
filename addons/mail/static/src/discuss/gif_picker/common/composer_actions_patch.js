<<<<<<< 3ec6b98c4b4d9e0afa7b5bcef6406e773f98a4c0
import { pickerGetAnchor, registerComposerAction } from "@mail/core/common/composer_actions";
||||||| 9f433f34502aa8fcb7558121e2877bb81cef075d
import {
    registerComposerAction,
    pickerGetAnchor,
    pickerSetup,
} from "@mail/core/common/composer_actions";
=======
import {
    registerComposerAction,
    pickerGetAnchor,
    pickerOnClose,
    pickerSetup,
} from "@mail/core/common/composer_actions";
>>>>>>> 2547f8d66ac87fd0d3d16b30815a37c817763de4
import { markup } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { markEventHandled } from "@web/core/utils/misc";
import { GifPicker } from "./gif_picker";

registerComposerAction("add-gif", {
    actionPanelComponent: GifPicker,
    actionPanelComponentProps: ({ action, owner }) => ({
        onSelect: async (gif) => {
            const gifUrl = gif.media_formats.tinygif.url;
            const href = encodeURI(gifUrl);
            await owner._sendMessage(
                markup`<a href="${href}" target="_blank" rel="noreferrer noopener">${gifUrl}</a>`,
                { parentId: owner.props.composer.replyToMessage?.id }
            );
        },
        onClose: () => action.actionPanelClose(),
    }),
    actionPanelName: _t("GIF"),
    actionPanelOpen(...args) {
        const anchorEl = pickerGetAnchor(...args);
        this.popover?.open(anchorEl, this.actionPanelComponentProps);
    },
    condition: ({ composer, owner, store }) =>
        (store.hasGifPickerFeature || store.self_user?.is_admin) &&
        !owner.env.inChatter &&
        !composer.message,
    icon: "gif_box",
    name: _t("Send GIF"),
    onSelected(params, ev) {
        markEventHandled(ev, "Composer.onClickAddGif");
    },
<<<<<<< 3ec6b98c4b4d9e0afa7b5bcef6406e773f98a4c0
    setup({ store }) {
||||||| 9f433f34502aa8fcb7558121e2877bb81cef075d
    setup({ store }) {
        pickerSetup();
=======
    setup({ owner, store }) {
        pickerSetup();
>>>>>>> 2547f8d66ac87fd0d3d16b30815a37c817763de4
        if (store.env.services.ui.isSmall) {
            return;
        }
        this.popover = usePopover(GifPicker, {
            arrow: false,
            onClose: () => {
                this.actionPanelClose();
                pickerOnClose(owner);
            },
        });
    },
    sequence: ({ owner }) => (!owner.env.inDiscussApp ? 40 : undefined),
    sequenceQuick: ({ owner }) => (owner.env.inDiscussApp ? 15 : undefined),
});
