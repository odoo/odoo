import {
    Component,
    onMounted,
    onWillUnmount,
    signal,
    t,
    useListener,
    useOnChange,
    useProps,
} from "@odoo/owl";

function useResizable({
    containerRef,
    handleRef,
    getInitialWidth = () => 400,
    getMinWidth = () => 400,
    onResize = () => {},
    getResizeSide = () => "end",
}) {
<<<<<<< 98404abb395b4354a0719855d2b9f7765df26c32
    const resizeableProps = useProps(resizablePanelProps);
||||||| fe880c214b0d6817ea0974b3527d6f0a01db6da9
    containerRef = typeof containerRef == "string" ? useRef(containerRef) : containerRef;
    handleRef = typeof handleRef == "string" ? useRef(handleRef) : handleRef;
    const props = useComponent().props;
=======
    containerRef = typeof containerRef == "string" ? useRef(containerRef) : containerRef;
    handleRef = typeof handleRef == "string" ? useRef(handleRef) : handleRef;
    const component = useComponent();
    const props = component.props;
>>>>>>> 83dbbe893b8d10df7ce1c52b5f980d95f18e2b33

    let isChangingSize = false;

    useListener(document, "mouseup", () => onMouseUp());
    useListener(document, "mousemove", (ev) => onMouseMove(ev));

    useListener(window, "resize", () => {
        if (!containerRef()) {
            return;
        }
        const limit = getLimitWidth();
        if (getContainerRect().width >= limit) {
            resize(computeFinalWidth(limit));
        }
    });

    let docDirection;
    useOnChange(
        () => [containerRef()],
        (container) => {
            if (container) {
                docDirection = getComputedStyle(container).direction;
            }
        }
    );

    onMounted(() => {
<<<<<<< 98404abb395b4354a0719855d2b9f7765df26c32
        const handleEl = handleRef();
        if (handleEl) {
            resize(Math.max(initialWidth, getMinWidth(resizeableProps) || 0));
            handleEl.addEventListener("mousedown", onMouseDown);
||||||| fe880c214b0d6817ea0974b3527d6f0a01db6da9
        if (handleRef.el) {
            resize(Math.max(initialWidth, getMinWidth(props) || 0));
            handleRef.el.addEventListener("mousedown", onMouseDown);
=======
        if (handleRef.el) {
            handleRef.el.addEventListener("mousedown", onMouseDown);
>>>>>>> 83dbbe893b8d10df7ce1c52b5f980d95f18e2b33
        }
    });

<<<<<<< 98404abb395b4354a0719855d2b9f7765df26c32
||||||| fe880c214b0d6817ea0974b3527d6f0a01db6da9
    onWillUpdateProps((nextProps) => {
        minWidth = getMinWidth(nextProps);
        resizeSide = getResizeSide(nextProps);
    });

=======
    useLayoutEffect(
        (initialWidth) => {
            if (handleRef.el) {
                resize(Math.max(initialWidth, getMinWidth(component.props) || 0));
            }
        },
        () => [getInitialWidth(component.props)]
    );

    onWillUpdateProps((nextProps) => {
        minWidth = getMinWidth(nextProps);
        resizeSide = getResizeSide(nextProps);
    });

>>>>>>> 83dbbe893b8d10df7ce1c52b5f980d95f18e2b33
    onWillUnmount(() => {
        handleRef()?.removeEventListener("mousedown", onMouseDown);
    });

    function onMouseDown() {
        isChangingSize = true;
        document.body.classList.add("pe-none", "user-select-none");
    }

    function onMouseUp() {
        isChangingSize = false;
        document.body.classList.remove("pe-none", "user-select-none");
    }

    function onMouseMove(ev) {
        if (!isChangingSize || !containerRef()) {
            return;
        }
        const resizeSide = getResizeSide(resizeableProps);
        const direction =
            (docDirection === "ltr" && resizeSide === "end") ||
            (docDirection === "rtl" && resizeSide === "start")
                ? 1
                : -1;
        const fixedSide = direction === 1 ? "left" : "right";
        const containerRect = getContainerRect();
        const newWidth = (ev.clientX - containerRect[fixedSide]) * direction;
        resize(computeFinalWidth(newWidth));
    }

    function computeFinalWidth(targetContainerWidth) {
        const handleEl = handleRef();
        const handlerSpacing = handleEl ? handleEl.offsetWidth / 2 : 10;
        const w = Math.max(getMinWidth(resizeableProps), targetContainerWidth + handlerSpacing);
        const limit = getLimitWidth();
        return Math.min(w, limit - handlerSpacing);
    }

    function getContainerRect() {
        const container = containerRef();
        const offsetParent = container.offsetParent;
        let containerRect = {};
        if (!offsetParent) {
            containerRect = container.getBoundingClientRect();
        } else {
            containerRect.left = container.offsetLeft;
            containerRect.right = container.offsetLeft + container.offsetWidth;
            containerRect.width = container.offsetWidth;
        }
        return containerRect;
    }

    function getLimitWidth() {
        const offsetParent = containerRef().offsetParent;
        return offsetParent ? offsetParent.offsetWidth : window.innerWidth;
    }

    function resize(width) {
        containerRef().style.setProperty("width", `${width}px`);
        onResize(width);
    }
}

export const resizablePanelProps = {
    onResize: t.function().optional(() => () => {}),
    initialWidth: t.number().optional(),
    minWidth: t.number().optional(400),
    class: t.string().optional(""),
    handleSide: t.selection(["start", "end"]).optional("end"),
};

export class ResizablePanel extends Component {
    static template = "web_studio.ResizablePanel";

    static components = {};
    props = useProps(resizablePanelProps);

    containerRef = signal.ref();
    handleRef = signal.ref();

    setup() {
        useResizable({
            containerRef: this.containerRef,
            handleRef: this.handleRef,
            onResize: this.props.onResize,
            getInitialWidth: (props) => props.initialWidth || 400,
            getMinWidth: (props) => props.minWidth,
            getResizeSide: (props) => props.handleSide,
        });
    }

    get class() {
        const classes = this.props.class.split(" ");
        if (!classes.some((cls) => cls.startsWith("position-"))) {
            classes.push("position-relative");
        }
        return classes.join(" ");
    }
}
