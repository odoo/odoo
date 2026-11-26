import { Component, onMounted, onWillUnmount, proxy, t, usePlugin, useProps } from '@odoo/owl';
import { WebsiteMenusPlugin } from "@website/core/website_menus_plugin";
import { ItemAddedNotification } from '@website_sale/js/cart_notification/item_added_notification/item_added_notification';
import { WarningNotification } from '@website_sale/js/cart_notification/warning_notification/warning_notification';

export class CartNotificationContainer extends Component {
    static components = { ItemAddedNotification, WarningNotification };
    static template = 'website_sale.CartNotificationContainer';
    props = useProps({
        notifications: t.instanceOf(Set),
    });

    setup() {
        this.state = proxy({
            notifications: this.props.notifications,
            headerChangeCount: 0,
        });
        this.website_menus = usePlugin(WebsiteMenusPlugin);

        // Ensure the notification is never on top of any header.
        let cleanup;
        onMounted(() => {
            cleanup = this.website_menus.registerCallback(
                this._adaptToHeaderChange.bind(this)
            );
        });
        onWillUnmount(() => cleanup?.());
    }

    /**
     * The top position (in px) of the notifications, based on the navbar height.
     *
     * This prevents the notifications from being shown in front of the navbar.
     * It is only computed when rendering notifications: computing it forces the
     * browser to compute the layout of the page.
     */
    get topOffset() {
        this.state.headerChangeCount; // Render again when the header changes.
        let position = 0;

        for (const el of document.querySelectorAll('.o_top_fixed_element')) {
            const { height, top } = el.getBoundingClientRect()
            // Add the element’s visible height; top < 0 for the portion scrolled out
            position += height + top;
        }
        return position;
    }

    _adaptToHeaderChange() {
        if (this.state.notifications.size) {
            this.state.headerChangeCount++;
        }
    }
}
