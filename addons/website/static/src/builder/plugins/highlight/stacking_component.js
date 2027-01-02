import { xml, Component, proxy, signal, t, useOnChange, useProps } from "@odoo/owl";
import { POSITION_BUS } from "@web/core/position/position_hook";

export function useStackingComponentState() {
    const stack = proxy([]);
    let counter = 0;
    const push = (component, props, title, withPrevious) => {
        stack.push({ id: counter++, component, props, title, withPrevious });
    };
    const pop = () => stack.pop();

    return { push, pop, stack };
}

export class StackingComponent extends Component {
    static template = xml`
        <t t-foreach="this.stack" t-as="componentSpec" t-key="componentSpec.id">
            <div data-prevent-closing-overlay="true" t-if="componentSpec_last" t-ref="this.contentRef" t-attf-class="{{this.props.class}} {{componentSpec_last ? '': 'd-none' }}" t-att-style="this.props.style">
                <div t-if="this.stack.length > 1 || componentSpec.title" class="d-flex align-items-center">
                    <button t-if="this.stack.length > 1 and componentSpec.withPrevious" class="oi btn btn-secondary bg-transparent border-0" data-icon="keyboard_arrow_left" aria-label="Go back" t-on-click="this.props.stackState.pop"></button>
                    <span t-out="componentSpec.title" t-att-class="{ 'cursor-pointer': componentSpec.withPrevious }" t-on-click="this.props.stackState.pop"/>
                </div>
                <t t-component="componentSpec.component" t-props="componentSpec.props" />
            </div>
        </t>
    `;
    props = useProps({
        stackState: t.object(),
        class: t.string().optional(),
        style: t.string().optional(),
        close: t.function().optional(),
    });
    contentRef = signal.ref();
    setup() {
        this.stack = proxy(this.props.stackState.stack);
        useOnChange(
            () => [this.contentRef()],
            (el) => {
                if (el) {
                    // Recompute the positioning of the popover if any.
                    this.env[POSITION_BUS]?.trigger("update");
                }
            }
        );
    }
}
