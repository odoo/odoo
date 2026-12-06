import { Component, proxy, t, useOnChange, useProps } from "@odoo/owl";

let nextId = 1;

export function getLinkUrlParametersProps(state) {
    return {
        url: state.url,
        onUrlChange: (url) => {
            state.url = url;
        },
    };
}

export class LinkUrlParameters extends Component {
    static template = "html_builder.LinkUrlParameters";
    props = useProps({ url: t.string(), onUrlChange: t.function() });

    setup() {
        const [urlWithoutHash, ...hash] = this.props.url.split("#");
        const [base, ...query] = urlWithoutHash.split("?");
        const fragment = hash.join("#");
        this.parameters = proxy(
            [...new URLSearchParams(query.join("?"))].map(([name, value]) => ({
                id: nextId++,
                name,
                value,
            }))
        );
        useOnChange(
            () => [this.queryParams()],
            (search) =>
                this.props.onUrlChange(
                    `${base}${search && `?${search}`}${fragment && `#${fragment}`}` || "#"
                ),
            { initialRun: false }
        );
    }

    queryParams() {
        return new URLSearchParams(
            this.parameters
                .filter((parameter) => parameter.name)
                .map((parameter) => [parameter.name, parameter.value])
        ).toString();
    }

    addParameter() {
        this.parameters.push({ id: nextId++, name: "", value: "" });
    }

    removeParameter(index) {
        this.parameters.splice(index, 1);
    }
}
