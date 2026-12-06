import { Component, t, useProps } from "@odoo/owl";

/** Shows whether the setting toggled by a dropdown action is on; the action handles the click. */
export class ActionSwitch extends Component {
    static template = "mail.ActionSwitch";
    props = useProps({ checked: t.boolean() });
}
