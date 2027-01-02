import { StyleAction } from "@html_builder/core/core_builder_action_plugin";
import { Plugin } from "@html_editor/plugin";
import { registry } from "@web/core/registry";

export class EventSponsorsOptionPlugin extends Plugin {
    static id = "eventSponsorsOption";
    resources = {
        builder_actions: {
            SetSponsorStyleAction,
        },
    };
}

export class SetSponsorStyleAction extends StyleAction {
    static id = "setSponsorStyle";
    static dependencies = ["builderActions", "color"];

    setup() {
        this.preview = false;
    }

    apply({ params: { mainParam: styleName }, value }) {
        return this.dependencies.builderActions.getAction("customizeWebsiteVariable").apply({
            params: { mainParam: `event-sponsor-${styleName}` },
            // A lone keyword would be printed between quotes in the CSS.
            value: styleName === "border-style" ? `${value} ${value}` : value,
        });
    }
}

registry.category("website-plugins").add(EventSponsorsOptionPlugin.id, EventSponsorsOptionPlugin);
