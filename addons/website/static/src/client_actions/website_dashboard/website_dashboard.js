import { useLayoutEffect } from "@web/owl2/utils";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { Layout } from "@web/search/layout";
import { Component, proxy } from "@odoo/owl";
import { KeepLast } from "@web/core/utils/concurrency";
import { useService } from "@web/core/utils/hooks";
import { BaseBadgesField } from "@web/views/fields/badges_selection/base_badges_field";
import { DocumentationLink } from "@web/views/widgets/documentation_link/documentation_link";

class WebsiteDashboard extends Component {
    static template = "website.WebsiteDashboardMain";
    static components = { Layout, DocumentationLink, BaseBadgesField };

    setup() {
        super.setup();
        this.keepLast = new KeepLast();
        this.ui = useService("ui");

        this.state = proxy({
            website: false,
            groups: {},
            websites: [],
            dashboards: {},
        });

        useLayoutEffect(
            () => {
                this.fetchData();
            },
            () => [this.state.website]
        );
    }

    get display() {
        return {
            controlPanel: {},
        };
    }

    get websiteBadgesProps() {
        const { websites } = this.state;
        const selected = websites.find((website) => website.selected);
        return {
            // BaseBadgesField is a field component, so `name` and `record`
            // are required props, but it only renders the badges from the
            // props below and never reads them: dummy values are enough.
            name: "website_id",
            record: {},
            options: websites.map((website) => [website.id, website.name]),
            value: selected.id,
            string: selected.name,
            badgeLimit: this.ui.isSmall ? 2 : 5,
            onChange: (websiteId) => (this.state.website = websiteId),
        };
    }

    async fetchData() {
        const dashboardData = await this.keepLast.add(
            rpc("/website/fetch_dashboard_data", {
                website_id: this.state.website,
            })
        );
        Object.assign(this.state, dashboardData);
    }
}

registry.category("actions").add("backend_dashboard", WebsiteDashboard);
