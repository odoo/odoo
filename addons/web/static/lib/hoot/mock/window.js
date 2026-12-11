/** @odoo-module */

import { EventBus } from "@odoo/owl";
import { _getCurrentDimensions, _getDocument, _getWindow } from "@web/../lib/hoot-dom/helpers/dom";
import {
    _mockedCancelAnimationFrame,
    _mockedClearInterval,
    _mockedClearTimeout,
    _mockedRequestAnimationFrame,
    _mockedSetInterval,
    _mockedSetTimeout,
} from "@web/../lib/hoot-dom/helpers/time";
import { interactor } from "../../hoot-dom/hoot_dom_utils";
import { MockEventTarget, strictEqual, waitForDocument } from "../hoot_utils";
import { ensureTest, getRunner } from "../main_runner";
import {
    MockAnimation,
    mockedAnimate,
    mockedScroll,
    mockedScrollBy,
    mockedScrollIntoView,
    mockedScrollTo,
    mockedWindowScroll,
    mockedWindowScrollBy,
    mockedWindowScrollTo,
} from "./animation";
import { MockConsole } from "./console";
import { MockDate, MockIntl } from "./date";
import { cleanupIndexedDB, MockIDBFactory } from "./indexed_db";
import { MockClipboardItem, mockNavigator } from "./navigator";
import {
    MockBlob,
    MockBroadcastChannel,
    MockCacheStorage,
    MockMessageChannel,
    MockMessagePort,
    MockRequest,
    MockResponse,
    MockSharedWorker,
    MockURL,
    MockWebSocket,
    MockWorker,
    MockXMLHttpRequest,
    MockXMLHttpRequestUpload,
    mockCookie,
    mockHistory,
    mockLocation,
    mockedFetch,
} from "./network";
import { MockNotification } from "./notification";
import { cleanupResources, getDisposableDescriptors } from "./resources";
import { cleanupStorage, MockStorage } from "./storage";
import {
    cleanupWebAudio,
    MockAnalyserNode,
    MockAudioBufferSourceNode,
    MockAudioContext,
    MockAudioWorkletNode,
    MockGainNode,
    MockMediaStreamAudioDestinationNode,
    MockMediaStreamAudioSourceNode,
} from "./web_audio";

//-----------------------------------------------------------------------------
// Global
//-----------------------------------------------------------------------------

const {
    AbortController,
    AbortSignal,
    EventTarget,
    HTMLAnchorElement,
    HTMLMediaElement,
    MutationObserver,
    Number: { isNaN: $isNaN, parseFloat: $parseFloat },
    Object: {
        assign: $assign,
        defineProperties: $defineProperties,
        defineProperty: $defineProperty,
        entries: $entries,
        getOwnPropertyDescriptor: $getOwnPropertyDescriptor,
        getPrototypeOf: $getPrototypeOf,
        keys: $keys,
        hasOwn: $hasOwn,
    },
    Reflect: { ownKeys: $ownKeys },
    Set,
    WeakMap,
    WeakSet,
} = globalThis;

const { addEventListener, removeEventListener } = EventTarget.prototype;
const { pause: $pause, play: $play } = HTMLMediaElement.prototype;
const { preventDefault } = Event.prototype;

//-----------------------------------------------------------------------------
// Internal
//-----------------------------------------------------------------------------

/**
 * @param {unknown} target
 * @param {Record<string, PropertyDescriptor>} descriptors
 */
function applyPropertyDescriptors(target, descriptors) {
    if (!originalDescriptors.has(target)) {
        originalDescriptors.set(target, {});
    }
    const targetDescriptors = originalDescriptors.get(target);
    const ownerDecriptors = new Map();
    for (const [property, rawDescriptor] of $entries(descriptors)) {
        const owner = findPropertyOwner(target, property);
        targetDescriptors[property] = $getOwnPropertyDescriptor(owner, property);
        const descriptor = { ...rawDescriptor };
        if ("value" in descriptor) {
            descriptor.writable = false;
        }
        if (!ownerDecriptors.has(owner)) {
            ownerDecriptors.set(owner, {});
        }
        const nextDescriptors = ownerDecriptors.get(owner);
        nextDescriptors[property] = descriptor;
    }
    for (const [owner, nextDescriptors] of ownerDecriptors) {
        $defineProperties(owner, nextDescriptors);
    }
}

/**
 * @param {string[]} [changedKeys]
 */
function callMediaQueryChanges(changedKeys) {
    for (const mediaQueryList of mediaQueryLists) {
        if (!changedKeys || changedKeys.some((key) => mediaQueryList.media.includes(key))) {
            const event = new MediaQueryListEvent("change", {
                matches: mediaQueryList.matches,
                media: mediaQueryList.media,
            });
            mediaQueryList.dispatchEvent(event);
        }
    }
}

/**
 * @template T
 * @param {T} target
 * @param {keyof T} property
 */
function findOriginalDescriptor(target, property) {
    if (originalDescriptors.has(target)) {
        const descriptors = originalDescriptors.get(target);
        if (descriptors && property in descriptors) {
            return descriptors[property];
        }
    }
    return null;
}

/**
 * @param {unknown} object
 * @param {string} property
 * @returns {unknown}
 */
function findPropertyOwner(object, property) {
    if ($hasOwn(object, property)) {
        return object;
    }
    const prototype = $getPrototypeOf(object);
    if (prototype) {
        return findPropertyOwner(prototype, property);
    }
    return object;
}

/**
 * @param {unknown} object
 */
function getTouchDescriptors(object) {
    const descriptors = {};
    const toDelete = [];
    for (const eventName of TOUCH_EVENTS) {
        const fnName = `on${eventName}`;
        if (fnName in object) {
            const owner = findPropertyOwner(object, fnName);
            descriptors[fnName] = $getOwnPropertyDescriptor(owner, fnName);
        } else {
            toDelete.push(fnName);
        }
    }
    /** @type {({ descriptors?: Record<string, PropertyDescriptor>; toDelete?: string[]})} */
    const result = {};
    if ($keys(descriptors).length) {
        result.descriptors = descriptors;
    }
    if (toDelete.length) {
        result.toDelete = toDelete;
    }
    return result;
}

/**
 * @param {typeof globalThis} view
 */
function getTouchTargets(view) {
    return [view, view.Document.prototype];
}

/**
 * @param {typeof globalThis} view
 */
function getWatchedEventTargets(view) {
    return [
        view,
        view.document,
        // Permanent DOM elements
        view.HTMLDocument.prototype,
        view.HTMLBodyElement.prototype,
        view.HTMLHeadElement.prototype,
        view.HTMLHtmlElement.prototype,
        // Other event targets
        EventBus.prototype,
        MockEventTarget.prototype,
        view.MediaStreamTrack.prototype,
        view.RTCDataChannel.prototype,
        view.RTCPeerConnection.prototype,
    ];
}

/**
 * @param {string} type
 * @returns {PropertyDescriptor}
 */
function makeEventDescriptor(type) {
    let callback = null;
    return {
        enumerable: true,
        configurable: true,
        get() {
            return callback;
        },
        set(value) {
            if (callback === value) {
                return;
            }
            if (typeof callback === "function") {
                this.removeEventListener(type, callback);
            }
            callback = value;
            if (typeof callback === "function") {
                this.addEventListener(type, callback);
            }
        },
    };
}

/**
 * @param {string} mediaQueryString
 */
function matchesQueryPart(mediaQueryString) {
    const [, key, value] = mediaQueryString.match(R_MEDIA_QUERY_PROPERTY) || [];
    let match = false;
    if (mockMediaValues[key]) {
        match = strictEqual(value, mockMediaValues[key]);
    } else if (key) {
        switch (key) {
            case "max-height": {
                match = _getCurrentDimensions().height <= $parseFloat(value);
                break;
            }
            case "max-width": {
                match = _getCurrentDimensions().width <= $parseFloat(value);
                break;
            }
            case "min-height": {
                match = _getCurrentDimensions().height >= $parseFloat(value);
                break;
            }
            case "min-width": {
                match = _getCurrentDimensions().width >= $parseFloat(value);
                break;
            }
            case "orientation": {
                const { width, height } = _getCurrentDimensions();
                match = value === "landscape" ? width > height : width < height;
                break;
            }
        }
    }
    return mediaQueryString.startsWith("not") ? !match : match;
}

/**
 * Returns the signal of the current job (test, or suite outside of tests), which
 * is aborted after it to remove all listeners bound to it in a single native call.
 */
function getJobSignal() {
    const runner = getRunner();
    const { suite, test } = runner.getCurrent();
    const job = test || suite;
    if (!jobControllers.has(job)) {
        const controller = new AbortController();
        jobControllers.set(job, controller);
        runner.after(() => {
            jobControllers.delete(job);
            controller.abort();
        });
    }
    return jobControllers.get(job).signal;
}

/** @type {typeof addEventListener} */
function mockedAddEventListener(type, listener, options) {
    const runner = getRunner();
    if (runner.dry || !runner.suiteStack.length) {
        // Ignore listeners during dry run or outside of a test suite
        return;
    }
    if (R_OWL_SYNTHETIC_LISTENER.test(String(listener))) {
        // Ignore cleanup for Owl synthetic listeners
        return addEventListener.call(this, type, listener, options);
    }
    const jobSignal = getJobSignal();
    const nextOptions = typeof options === "object" ? { ...options } : { capture: !!options };
    nextOptions.signal = nextOptions.signal
        ? AbortSignal.any([nextOptions.signal, jobSignal])
        : jobSignal;
    return addEventListener.call(this, type, listener, nextOptions);
}

/** @type {Document["elementFromPoint"]} */
function mockedElementFromPoint(...args) {
    return mockedElementsFromPoint.call(this, ...args)[0];
}

/**
 * Mocked version of {@link document.elementsFromPoint} to:
 * - remove "HOOT-..." elements from the result
 * - put the <body> & <html> elements at the end of the list, as they may be ordered
 *  incorrectly due to the fixture being behind the body.
 * @type {Document["elementsFromPoint"]}
 */
function mockedElementsFromPoint(...args) {
    const { value: elementsFromPoint } = findOriginalDescriptor(this, "elementsFromPoint");
    const result = [];
    let hasDocumentElement = false;
    let hasBody = false;
    for (const element of elementsFromPoint.call(this, ...args)) {
        if (element.tagName.startsWith("HOOT")) {
            continue;
        }
        if (element === this.body) {
            hasBody = true;
        } else if (element === this.documentElement) {
            hasDocumentElement = true;
        } else {
            result.push(element);
        }
    }
    if (hasBody) {
        result.push(this.body);
    }
    if (hasDocumentElement) {
        result.push(this.documentElement);
    }
    return result;
}

function mockedHref() {
    return this.hasAttribute("href") ? new MockURL(this.getAttribute("href")).href : "";
}

/** @type {typeof matchMedia} */
function mockedMatchMedia(mediaQueryString) {
    return new MockMediaQueryList(mediaQueryString);
}

function mockedPreventDefault() {
    preventedEvents.add(this);
    return preventDefault.call(this, ...arguments);
}

/** @type {typeof removeEventListener} */
function mockedRemoveEventListener(...args) {
    if (getRunner().dry) {
        // Ignore listeners during dry run
        return;
    }
    return removeEventListener.call(this, ...args);
}

/**
 * Playing media elements keep playing (and are kept alive by the browser, like the
 * ones given a source object) once detached from the DOM, and until the end of the
 * whole run when looping: they are tracked to be paused after the job.
 *
 * @type {HTMLMediaElement["play"]}
 */
function mockedPlay() {
    trackMediaElement(this);
    return $play.call(this);
}

/**
 * Media elements playing a live source (e.g. a `MediaStream`) are kept alive by
 * the browser, along with everything they reference, until their source is removed,
 * even once detached from the DOM: they are tracked to remove it after the job.
 *
 * @param {MediaProvider | null} value
 */
function mockedSetSrcObject(value) {
    if (value) {
        trackMediaElement(this);
    }
    srcObjectDescriptor.set.call(this, value);
}

/**
 * @param {MutationRecord[]} mutations
 */
function observeAddedNodes(mutations) {
    const runner = getRunner();
    for (const mutation of mutations) {
        for (const node of mutation.addedNodes) {
            if (runner.dry) {
                node.remove();
            } else {
                runner.after(node.remove.bind(node));
            }
        }
    }
}

/**
 * @param {PointerEvent} ev
 */
function onAnchorHrefClick(ev) {
    if (ev.defaultPrevented) {
        return;
    }
    const href = ev.target.closest("a[href]")?.href;
    if (!href) {
        return;
    }

    ev.preventDefault();

    // Assign href to mock location instead of actual location
    mockLocation.href = href;

    const [, hash] = href.split("#");
    if (hash) {
        // Scroll to the target element if the href is/has a hash
        _getDocument().getElementById(hash)?.scrollIntoView();
    }
}

function onWindowResize() {
    callMediaQueryChanges();
}

/**
 * @param {typeof globalThis} view
 */
function restoreTouch(view) {
    const touchObjects = getTouchTargets(view);
    for (let i = 0; i < touchObjects.length; i++) {
        const object = touchObjects[i];
        const { descriptors, toDelete } = originalTouchFunctions[i];
        if (descriptors) {
            $defineProperties(object, descriptors);
        }
        if (toDelete) {
            for (const fnName of toDelete) {
                delete object[fnName];
            }
        }
    }
}

/**
 * Elements used outside of tests (e.g. by Hoot's own UI) are not tracked.
 *
 * @param {HTMLMediaElement} element
 */
function trackMediaElement(element) {
    if (getRunner()?.getCurrent().suite) {
        mediaElements.add(element);
    }
}

class MockMediaQueryList extends MockEventTarget {
    static publicListeners = ["change"];

    get matches() {
        return this.media
            .split(R_COMMA)
            .some((orPart) => orPart.split(R_AND).every(matchesQueryPart));
    }

    /**
     * @param {string} mediaQueryString
     */
    constructor(mediaQueryString) {
        super(...arguments);

        this.media = mediaQueryString.trim().toLowerCase();

        mediaQueryLists.add(this);
    }
}

const DEFAULT_MEDIA_VALUES = {
    "display-mode": "browser",
    pointer: "fine",
    "prefers-color-scheme": "light",
    "prefers-reduced-motion": "reduce",
};

const TOUCH_EVENTS = ["touchcancel", "touchend", "touchmove", "touchstart"];

const R_AND = /\s*\band\b\s*/;
const R_COMMA = /\s*,\s*/;
const R_MEDIA_QUERY_PROPERTY = /\(\s*([\w-]+)\s*:\s*(.+)\s*\)/;
const R_OWL_SYNTHETIC_LISTENER = /\bnativeToSyntheticEvent\b/;

/** @type {WeakMap<import("../core/job").Job, AbortController>} */
const jobControllers = new WeakMap();
/** @type {WeakMap<unknown, Record<string, PropertyDescriptor>>} */
const originalDescriptors = new WeakMap();
const originalTouchFunctions = getTouchTargets(globalThis).map(getTouchDescriptors);

const hrefDescriptor = $getOwnPropertyDescriptor(HTMLAnchorElement.prototype, "href");
/** @type {Set<HTMLMediaElement>} */
const mediaElements = new Set();
/** @type {Set<MockMediaQueryList>} */
const mediaQueryLists = new Set();
const mockCaches = new MockCacheStorage();
const mockConsole = new MockConsole();
const mockIndexedDB = new MockIDBFactory();
const mockLocalStorage = new MockStorage();
const mockMediaValues = { ...DEFAULT_MEDIA_VALUES };
const mockSessionStorage = new MockStorage();
/** @type {WeakSet<Event>} */
const preventedEvents = new WeakSet();
const srcObjectDescriptor = $getOwnPropertyDescriptor(HTMLMediaElement.prototype, "srcObject");
let mockTitle = "";

// Mock descriptors
const DOCUMENT_MOCK_DESCRIPTORS = {
    cookie: {
        get: () => mockCookie.get(),
        set: (value) => mockCookie.set(value),
    },
    elementFromPoint: { value: mockedElementFromPoint },
    elementsFromPoint: { value: mockedElementsFromPoint },
    title: {
        get: () => mockTitle,
        set: (value) => (mockTitle = value),
    },
};
/**
 * Descriptors applied on the prototypes of the native classes they are mapped to.
 *
 * @type {Record<string, Record<string, PropertyDescriptor>>}
 */
const PROTOTYPE_MOCK_DESCRIPTORS = {
    Element: {
        animate: { value: mockedAnimate },
        scroll: { value: mockedScroll },
        scrollBy: { value: mockedScrollBy },
        scrollIntoView: { value: mockedScrollIntoView },
        scrollTo: { value: mockedScrollTo },
    },
    HTMLAnchorElement: {
        href: { ...hrefDescriptor, get: mockedHref },
    },
    HTMLMediaElement: {
        play: { value: mockedPlay },
        srcObject: { ...srcObjectDescriptor, set: mockedSetSrcObject },
    },
};
/**
 * Descriptors of the APIs only available in secure contexts, only mocked when
 * natively available to keep feature detection intact (e.g. `if (window.x)`).
 *
 * @type {Record<string, PropertyDescriptor>}
 */
const SECURE_CONTEXT_MOCK_DESCRIPTORS = {
    AudioWorkletNode: { value: MockAudioWorkletNode },
    caches: { value: mockCaches },
};
const WINDOW_MOCK_DESCRIPTORS = {
    ...getDisposableDescriptors(globalThis),
    AnalyserNode: { value: MockAnalyserNode },
    Animation: { value: MockAnimation },
    AudioBufferSourceNode: { value: MockAudioBufferSourceNode },
    AudioContext: { value: MockAudioContext },
    Blob: { value: MockBlob },
    BroadcastChannel: { value: MockBroadcastChannel },
    cancelAnimationFrame: { value: _mockedCancelAnimationFrame, writable: false },
    clearInterval: { value: _mockedClearInterval, writable: false },
    clearTimeout: { value: _mockedClearTimeout, writable: false },
    ClipboardItem: { value: MockClipboardItem },
    console: { value: mockConsole, writable: false },
    Date: { value: MockDate, writable: false },
    fetch: { value: interactor("server", mockedFetch).as("fetch"), writable: false },
    GainNode: { value: MockGainNode },
    history: { value: mockHistory },
    indexedDB: { value: mockIndexedDB },
    innerHeight: { get: () => _getCurrentDimensions().height },
    innerWidth: { get: () => _getCurrentDimensions().width },
    Intl: { value: MockIntl },
    localStorage: { value: mockLocalStorage, writable: false },
    matchMedia: { value: mockedMatchMedia },
    MediaStreamAudioDestinationNode: { value: MockMediaStreamAudioDestinationNode },
    MediaStreamAudioSourceNode: { value: MockMediaStreamAudioSourceNode },
    MessageChannel: { value: MockMessageChannel },
    MessagePort: { value: MockMessagePort },
    navigator: { value: mockNavigator },
    Notification: { value: MockNotification },
    outerHeight: { get: () => _getCurrentDimensions().height },
    outerWidth: { get: () => _getCurrentDimensions().width },
    Request: { value: MockRequest, writable: false },
    requestAnimationFrame: { value: _mockedRequestAnimationFrame, writable: false },
    Response: { value: MockResponse, writable: false },
    scroll: { value: mockedWindowScroll },
    scrollBy: { value: mockedWindowScrollBy },
    scrollTo: { value: mockedWindowScrollTo },
    sessionStorage: { value: mockSessionStorage, writable: false },
    setInterval: { value: _mockedSetInterval, writable: false },
    setTimeout: { value: _mockedSetTimeout, writable: false },
    SharedWorker: { value: MockSharedWorker },
    URL: { value: MockURL },
    WebSocket: { value: MockWebSocket },
    Worker: { value: MockWorker },
    XMLHttpRequest: { value: MockXMLHttpRequest },
    XMLHttpRequestUpload: { value: MockXMLHttpRequestUpload },
};

//-----------------------------------------------------------------------------
// Exports
//-----------------------------------------------------------------------------

export function cleanupWindow() {
    const view = _getWindow();

    // Storages
    cleanupStorage(mockLocalStorage);
    cleanupStorage(mockSessionStorage);

    // IndexedDB
    cleanupIndexedDB();

    // Media
    for (const element of mediaElements) {
        $pause.call(element);
        if (srcObjectDescriptor.get.call(element)) {
            srcObjectDescriptor.set.call(element, null);
        }
    }
    mediaElements.clear();
    mediaQueryLists.clear();
    $assign(mockMediaValues, DEFAULT_MEDIA_VALUES);

    // Title
    mockTitle = "";

    // Web Audio
    cleanupWebAudio();

    // Listeners
    view.removeEventListener("click", onAnchorHrefClick);
    view.removeEventListener("resize", onWindowResize);

    // Head & body attributes
    const { head, body } = view.document;
    for (const { name } of head.attributes) {
        head.removeAttribute(name);
    }
    for (const { name } of body.attributes) {
        body.removeAttribute(name);
    }

    // Touch
    restoreTouch(view);

    // Disposable resources (e.g. observers)
    cleanupResources();
}

export function getTitle() {
    const doc = _getDocument();
    const titleDescriptor = findOriginalDescriptor(doc, "title");
    if (titleDescriptor) {
        return titleDescriptor.get.call(doc);
    } else {
        return doc.title;
    }
}

export function getViewPortHeight() {
    const view = _getWindow();
    const heightDescriptor = findOriginalDescriptor(view, "innerHeight");
    if (heightDescriptor) {
        return heightDescriptor.get.call(view);
    } else {
        return view.innerHeight;
    }
}

export function getViewPortWidth() {
    const view = _getWindow();
    const titleDescriptor = findOriginalDescriptor(view, "innerWidth");
    if (titleDescriptor) {
        return titleDescriptor.get.call(view);
    } else {
        return view.innerWidth;
    }
}

/**
 * @param {Event} event
 */
export function isPrevented(event) {
    return event.defaultPrevented || preventedEvents.has(event);
}

/**
 * @param {Record<string, string>} name
 */
export function mockMatchMedia(values) {
    ensureTest("mockMatchMedia");
    $assign(mockMediaValues, values);

    callMediaQueryChanges($keys(values));
}

/**
 * @param {Event} event
 */
export function mockPreventDefault(event) {
    $defineProperty(event, "preventDefault", {
        value: mockedPreventDefault,
    });
}

/**
 * @param {boolean} setTouch
 */
export function mockTouch(setTouch) {
    ensureTest("mockTouch");
    const objects = getTouchTargets(_getWindow());
    if (setTouch) {
        for (const object of objects) {
            const descriptors = {};
            for (const eventName of TOUCH_EVENTS) {
                const fnName = `on${eventName}`;
                if (!$hasOwn(object, fnName)) {
                    descriptors[fnName] = makeEventDescriptor(eventName);
                }
            }
            $defineProperties(object, descriptors);
        }
        mockMatchMedia({ pointer: "coarse" });
    } else {
        for (const object of objects) {
            for (const eventName of TOUCH_EVENTS) {
                delete object[`on${eventName}`];
            }
        }
        mockMatchMedia({ pointer: "fine" });
    }
}

/**
 * @param {typeof globalThis} [view=_getWindow()]
 */
export function patchWindow(view = _getWindow()) {
    // Window (doesn't need to be ready)
    applyPropertyDescriptors(view, WINDOW_MOCK_DESCRIPTORS);
    for (const [property, descriptor] of $entries(SECURE_CONTEXT_MOCK_DESCRIPTORS)) {
        if (property in view) {
            applyPropertyDescriptors(view, { [property]: descriptor });
        }
    }

    waitForDocument(view.document).then(() => {
        // Document
        applyPropertyDescriptors(view.document, DOCUMENT_MOCK_DESCRIPTORS);

        // Prototypes
        for (const [name, descriptors] of $entries(PROTOTYPE_MOCK_DESCRIPTORS)) {
            applyPropertyDescriptors(view[name].prototype, descriptors);
        }
    });
}

/**
 * @param {string} value
 */
export function setTitle(value) {
    const doc = _getDocument();
    const titleDescriptor = findOriginalDescriptor(doc, "title");
    if (titleDescriptor) {
        titleDescriptor.set.call(doc, value);
    } else {
        doc.title = value;
    }
}

export function setupWindow() {
    const view = _getWindow();

    // Listeners
    view.addEventListener("click", onAnchorHrefClick);
    view.addEventListener("resize", onWindowResize);
}

/**
 * @param {typeof globalThis} [view=_getWindow()]
 */
export function watchAddedNodes(view = _getWindow()) {
    const observer = new MutationObserver(observeAddedNodes);
    observer.observe(view.document.head, { childList: true });

    return function unwatchAddedNodes() {
        observer.disconnect();
    };
}

/**
 * @param {typeof globalThis} [view=_getWindow()]
 */
export function watchListeners(view = _getWindow()) {
    const targets = getRunner().headless
        ? [view.EventTarget.prototype]
        : getWatchedEventTargets(view);
    for (const target of targets) {
        target.addEventListener = mockedAddEventListener;
        target.removeEventListener = mockedRemoveEventListener;
    }

    return function unwatchAllListeners() {
        for (const target of targets) {
            target.addEventListener = addEventListener;
            target.removeEventListener = removeEventListener;
        }
    };
}

/**
 * Returns a function checking that the given target does not contain any unexpected
 * key. The list of accepted keys is the initial list of keys of the target, along
 * with an optional `whiteList` argument.
 *
 * @template T
 * @param {T} target
 * @param {string[]} [whiteList]
 * @example
 *  afterEach(watchKeys(window, ["odoo"]));
 */
export function watchKeys(target, whiteList) {
    const acceptedKeys = new Set($ownKeys(target).concat(whiteList || []));

    return function checkKeys() {
        for (const key of $ownKeys(target)) {
            if (!$isNaN($parseFloat(key)) || acceptedKeys.has(key)) {
                continue;
            }
            const descriptor = $getOwnPropertyDescriptor(target, key);
            if (descriptor.configurable) {
                delete target[key];
            } else if (descriptor.writable) {
                target[key] = undefined;
            }
        }
    };
}
