import { Component, onMounted, onWillUnmount, proxy, t, usePlugin, useProps } from '@odoo/owl';
import { WebsiteMenusPlugin } from "@website/core/website_menus_plugin";
import { ItemAddedNotification } from '@website_sale/components/cart_notification/item_added_notification/item_added_notification';
import { WarningNotification } from '@website_sale/components/cart_notification/warning_notification/warning_notification';

export class CartNotificationContainer extends Component {
    static components = { ItemAddedNotification, WarningNotification };
    static template = 'website_sale.CartNotificationContainer';
    props = useProps({
        notifications: t.instanceOf(Set),
    });

    setup() {
        this.state = proxy({
            notifications: this.props.notifications,
            topOffset: 0,
        });
        this.website_menus = usePlugin(WebsiteMenusPlugin);

        // Ensure the notification is never on top of any header.
        let cleanup;
        onMounted(() => {
            this._adaptToHeaderChange();
            cleanup = this.website_menus.registerCallback(
                this._adaptToHeaderChange.bind(this)
            );
        });
        onWillUnmount(() => cleanup?.());
    }

    /**
     * Set the top position (in px) of the notification based on the navbar height.
     *
     * This prevents the notification from being shown in front of the navbar.
     */
    _adaptToHeaderChange() {
        let position = 0;

        for (const el of document.querySelectorAll('.o_top_fixed_element')) {
            const { height, top } = el.getBoundingClientRect()
            // Add the element’s visible height; top < 0 for the portion scrolled out
            position += height + top;
        }

        if (this.state.topOffset !== position) {
            this.state.topOffset = position;
        }
    }
}
