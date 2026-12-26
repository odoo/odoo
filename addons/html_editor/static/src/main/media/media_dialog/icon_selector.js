import { getCSSVariableValue, getHtmlStyle } from "@html_editor/utils/formatting";
import { Component, onWillStart, proxy, t, useProps } from "@odoo/owl";
import { rpc } from "@web/core/network/rpc";
import { SearchMedia } from "./search_media";

/**
 * Search icons, matched against their name and tags in the backend.
 *
 * @param {string} [needle] search term; every icon is returned when empty
 * @returns {Promise<Array.<{id: string, name: string, dataIcon: string, hasFilledVersion: boolean, source: string}>>}
 */
async function searchIcons(needle = "") {
    // The full list only changes with the icon font, so it is served from the
    // cache until the assets version changes. Searches always hit the server.
    const settings = needle ? {} : { cache: { type: "disk" } };
    const rows = await rpc("/html_editor/icons_search", { needle }, settings);
    return rows.map(({ name, has_fill }) => ({
        id: name,
        name,
        dataIcon: name,
        hasFilledVersion: has_fill,
        source: name.startsWith("oi_") ? "oi" : "ms",
    }));
}

export class IconSelector extends Component {
    static mediaSpecificClasses = ["oi"];
    static mediaSpecificStyles = ["color", "background-color"];
    static mediaExtraClasses = [/^text-\S+$/, /^bg-\S+$/, /^fa-\S+$/];
    static tagNames = ["SPAN", "I"];
    static template = "html_editor.IconSelector";
    static components = {
        SearchMedia,
    };

    props = useProps({
        document: t
            .customValidator(t.object(), (p) => p.nodeType === Node.DOCUMENT_NODE)
            .optional(),
        id: t.string(),
        media: t.object().optional(),
        save: t.function(),
        selectedMedia: t.object(),
        selectMedia: t.function(),
    });

    setup() {
        this.state = proxy({
            needle: "",
            filteredIcons: [],
        });
        // The dialog is rendered outside of the edited document, so the icon
        // font selected there (e.g. sharp) has to be mirrored on the previews.
        const iconFontFamily = getCSSVariableValue(
            "icon-font-family",
            getHtmlStyle(this.props.document || document)
        )
            .replaceAll("'", "")
            .trim();
        this.iconsStyle = iconFontFamily ? `--icon-font-family: '${iconFontFamily}'` : undefined;
        onWillStart(async () => {
            this.allIcons = await searchIcons();
            this.state.filteredIcons = this.allIcons;
        });
    }

    isIconSelected(icon, filled) {
        return this.props.selectedMedia[this.props.id].some(
            (media) => media.id === icon.id && media.filled === filled
        );
    }

    async search(needle) {
        this.state.needle = needle;
        const lower = needle.toLowerCase();
        if (!lower) {
            this.state.filteredIcons = this.allIcons;
            return;
        }
        this.state.filteredIcons = await searchIcons(lower);
    }

    /**
     * Determines whether the icon being selected differs from the current media element.
     * For MS/OI icons this compares the data-icon attribute and filled state;
     * for FA icons it compares class names.
     *
     * @param {Object} icon
     * @returns {boolean}
     */
    iconHasChanged(icon, filled) {
        if (!this.props.media) {
            return false;
        }
        // Material Symbols and Odoo UI icons: compare data-icon and filled state
        const dataIconChanged = this.props.media.dataset.icon !== icon.dataIcon;
        const filledChanged = this.props.media.classList.contains("oi-filled") !== filled;
        return dataIconChanged || filledChanged;
    }

    async onClickIcon(icon, filled) {
        this.props.selectMedia({
            ...icon,
            filled,
            initialIconChanged: this.iconHasChanged(icon, filled),
        });
        await this.props.save();
    }

    onKeydown(ev) {
        if (ev.key !== "Tab" || ev.shiftKey || !ev.target.matches(".o_we_search")) {
            return;
        }
        const firstIcon = this.getIcons(ev.currentTarget)[0];
        if (firstIcon) {
            ev.preventDefault();
            ev.stopPropagation();
            firstIcon.focus();
        }
    }

    onKeydownIcon(ev, icon, filled) {
        if (ev.key === "Tab" && ev.shiftKey) {
            ev.preventDefault();
            ev.stopPropagation();
            this.focusSearch(ev.currentTarget);
            return;
        }
        if (ev.key === "Enter" || ev.key === " ") {
            ev.preventDefault();
            ev.stopPropagation();
            this.onClickIcon(icon, filled);
            return;
        }
        if (ev.key.length === 1 && !ev.altKey && !ev.ctrlKey && !ev.metaKey) {
            ev.preventDefault();
            ev.stopPropagation();
            this.focusSearch(ev.currentTarget, ev.key);
            return;
        }
        const step = {
            ArrowLeft: -1,
            ArrowRight: 1,
        }[ev.key];
        if (!step && ev.key !== "ArrowUp" && ev.key !== "ArrowDown") {
            return;
        }
        const icons = this.getIcons(ev.currentTarget);
        const rowSize = icons.findIndex((icon) => icon.offsetTop > icons[0].offsetTop) || icons.length;
        const offset = step || { ArrowUp: -rowSize, ArrowDown: rowSize }[ev.key];
        if (offset) {
            ev.preventDefault();
            ev.stopPropagation();
            icons[icons.indexOf(ev.currentTarget) + offset]?.focus();
        }
    }

    getIcons(el) {
        return [...(el.closest(".font-icons-icons") || el).querySelectorAll(".font-icons-icon")];
    }

    focusSearch(iconEl, key) {
        const input = iconEl.parentElement.previousElementSibling.querySelector(".o_we_search");
        input.focus();
        if (key) {
            input.setRangeText(
                key,
                input.selectionStart ?? input.value.length,
                input.selectionEnd ?? input.value.length,
                "end"
            );
            input.dispatchEvent(new Event("input", { bubbles: true }));
        }
    }

    /**
     * Utility methods, used by the MediaDialog component.
     */
    static createElements(selectedMedia, { document = window.document } = {}) {
        return selectedMedia.map((icon) => {
            const iconEl = document.createElement("span");
            // Material Symbols and Odoo UI icons: icon is identified by data-icon attribute
            iconEl.classList.add("oi");
            if (icon.filled) {
                iconEl.classList.add("oi-filled");
            }
            iconEl.dataset.icon = icon.dataIcon;
            return iconEl;
        });
    }
}
