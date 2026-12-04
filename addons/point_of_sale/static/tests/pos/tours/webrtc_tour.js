import { registry } from "@web/core/registry";
import {
    T1,
    T2,
    T3,
    LEAVE_TIMEOUT,
    SERVER_BACK_TIMEOUT,
    broadcast,
    checkCandidates,
    checkConnectionKept,
    checkConnectionRestarted,
    checkSignaling,
    checkSnoozes,
    clearLogs,
    closeOrderNotification,
    connectAndSayHi,
    cutServer,
    openDebugPopup,
    openTab,
    patchWebrtcForTests,
    reconnectServer,
    recordSnoozes,
    relayOnly,
    rememberIceCredentials,
    restartIce,
    sayToAll,
    showOrderNotification,
    waitAnnounceIgnored,
    waitIceRestarted,
    waitMessageFrom,
    waitOrderNotificationClosed,
    waitPeerLeft,
    waitPeersConnected,
} from "@point_of_sale/../tests/pos/tours/utils/webrtc_util";

patchWebrtcForTests();

const tours = registry.category("web_tour.tours");

// ----- test_webrtc_devices ----- //

// Opened in the order T2, T1, T3: T2 (bigger id, already open) announces back to T1, which
// sends the offer; T1 and T2 (smaller ids, already open) send their offer to T3.
const DEVICES_SIGNALING = {
    [T1]: [
        "sent announce to all",
        `received announce from ${T2}`,
        `sent offer to ${T2}`,
        `received answer from ${T2}`,
        `received announce from ${T3} to all`,
        `sent offer to ${T3}`,
        `received answer from ${T3}`,
    ],
    [T2]: [
        "sent announce to all",
        `received announce from ${T1} to all`,
        `sent announce to ${T1}`,
        `received offer from ${T1}`,
        `sent answer to ${T1}`,
        `received announce from ${T3} to all`,
        `sent offer to ${T3}`,
        `received answer from ${T3}`,
    ],
    [T3]: [
        "sent announce to all",
        `received offer from ${T1}`,
        `sent answer to ${T1}`,
        `received offer from ${T2}`,
        `sent answer to ${T2}`,
    ],
};

// Then T2 leaves the PoS: T1 and T3 remove it and keep talking. "Bye" lets T2 leave
// once nothing it sent is on the way.
function stayingDeviceTour({ self, other, hiAfter }) {
    return {
        steps: () =>
            [
                openDebugPopup(),
                connectAndSayHi({ peers: [T2, other], hiAfter }),
                checkCandidates([T2, other]),
                broadcast("Bye"),
                waitPeerLeft(T2, [other]),
                broadcast("Still here"),
                waitMessageFrom([other], "Still here"),
                // Leaving triggers no signaling.
                checkSignaling(DEVICES_SIGNALING[self]),
            ].flat(),
    };
}

tours.add("test_webrtc_devices_t1", stayingDeviceTour({ self: T1, other: T3, hiAfter: [] }));
tours.add("test_webrtc_devices_t2", {
    steps: () =>
        [
            openDebugPopup(),
            connectAndSayHi({ peers: [T1, T3], hiAfter: [T1] }),
            checkCandidates([T1, T3]),
            checkSignaling(DEVICES_SIGNALING[T2]),
            waitMessageFrom([T1, T3], "Bye"),
            {
                content: "Leave the PoS",
                trigger: ".modal",
                run: () => window.location.assign("/odoo"),
                expectUnloadPage: true,
            },
            {
                content: "Wait for the backend",
                trigger: ".o_main_navbar",
                timeout: LEAVE_TIMEOUT,
            },
        ].flat(),
});
tours.add("test_webrtc_devices_t3", stayingDeviceTour({ self: T3, other: T1, hiAfter: [T1, T2] }));

// ----- test_webrtc_server_cut_ice_restart ----- //

// Signaling of T1 (smaller id, opened first) and T2 connecting.
const CONNECT_SIGNALING = {
    [T1]: [
        "sent announce to all",
        `received announce from ${T2} to all`,
        `sent offer to ${T2}`,
        `received answer from ${T2}`,
    ],
    [T2]: ["sent announce to all", `received offer from ${T1}`, `sent answer to ${T1}`],
};

// Both cut from the server: they keep talking, then come back, announce again and
// ignore each other's announce, keeping the connection.
function serverBackSignaling(other) {
    return [
        "sent announce to all",
        `received announce from ${other} to all`,
        `ignored announce from ${other}: existing connection (connected)`,
    ];
}

// Then T1 restarts ICE twice: new ICE credentials, same connection and data channel.
// Checked by the credentials, not the path: on loopback, Chrome keeps the old one.
function restartSignaling(texts) {
    return [...texts, ...texts];
}

tours.add("test_webrtc_server_cut_ice_restart_t1", {
    steps: () =>
        [
            openDebugPopup(),
            connectAndSayHi({ peers: [T2], hiAfter: [] }),
            checkSignaling(CONNECT_SIGNALING[T1]),
            waitMessageFrom([T2], "Cut"),
            clearLogs(),
            cutServer(),
            broadcast("Hi without server"),
            waitMessageFrom([T2], "Hi without server"),
            checkConnectionKept(T2),
            checkSignaling([]),
            waitMessageFrom([T2], "Checked"),
            clearLogs(),
            reconnectServer(),
            broadcast("Back"),
            waitAnnounceIgnored(T2, { timeout: SERVER_BACK_TIMEOUT }),
            checkSignaling(serverBackSignaling(T2)),
            broadcast("Hi again"),
            waitMessageFrom([T2], "Hi again"),
            checkConnectionKept(T2),
            // ICE restarts.
            waitMessageFrom([T2], "Ready"),
            clearLogs(),
            rememberIceCredentials(T2),
            restartIce(T2),
            waitIceRestarted(T2),
            broadcast("Restarted"),
            waitMessageFrom([T2], "Restarted"),
            restartIce(T2),
            waitIceRestarted(T2),
            broadcast("Restarted again"),
            waitMessageFrom([T2], "Restarted again"),
            // The first connection was attempt 1.
            checkConnectionRestarted(T2, ["restarting (attempt 2)", "restarting (attempt 3)"]),
            checkSignaling(restartSignaling([`sent offer to ${T2}`, `received answer from ${T2}`])),
        ].flat(),
});
tours.add("test_webrtc_server_cut_ice_restart_t2", {
    steps: () =>
        [
            openDebugPopup(),
            connectAndSayHi({ peers: [T1], hiAfter: [T1] }),
            checkSignaling(CONNECT_SIGNALING[T2]),
            clearLogs(),
            cutServer(),
            broadcast("Cut"),
            waitMessageFrom([T1], "Hi without server"),
            broadcast("Hi without server"),
            checkConnectionKept(T1),
            checkSignaling([]),
            clearLogs(),
            broadcast("Checked"),
            waitMessageFrom([T1], "Back", { timeout: SERVER_BACK_TIMEOUT }),
            reconnectServer(),
            waitAnnounceIgnored(T1),
            checkSignaling(serverBackSignaling(T1)),
            broadcast("Hi again"),
            waitMessageFrom([T1], "Hi again"),
            checkConnectionKept(T1),
            // ICE restarts, started by T1.
            clearLogs(),
            rememberIceCredentials(T1),
            broadcast("Ready"),
            waitMessageFrom([T1], "Restarted"),
            waitIceRestarted(T1),
            broadcast("Restarted"),
            waitMessageFrom([T1], "Restarted again"),
            waitIceRestarted(T1),
            broadcast("Restarted again"),
            checkConnectionRestarted(T1, [
                "answering the restart (attempt 2)",
                "answering the restart (attempt 3)",
            ]),
            checkSignaling(restartSignaling([`received offer from ${T1}`, `sent answer to ${T1}`])),
        ].flat(),
});

// ----- test_webrtc_snooze ----- //

// T1 and T2 connected over WebRTC, T3 without WebRTC: the notification of an
// order closed on T1 closes on T2 over WebRTC and on T3 through the server,
// each handling it once.
const SNOOZED_ORDER = 4242;

// Messages
const SHOWN = "Shown"; // shown on the device: T1 can close it
const DONE = "Done"; // relayed by T1 after the snooze, which arrived before it
const CHECKED = "Checked"; // relayed by T3 once checked: T1's relayed snooze arrived before it

tours.add("test_webrtc_snooze_t1", {
    steps: () =>
        [
            openDebugPopup(),
            recordSnoozes(),
            waitPeersConnected([T2]),
            showOrderNotification(SNOOZED_ORDER),
            waitMessageFrom([T2, T3], SHOWN),
            closeOrderNotification(SNOOZED_ORDER),
            waitOrderNotificationClosed(SNOOZED_ORDER),
            relayOnly(DONE),
            waitMessageFrom([T3], CHECKED),
            checkSnoozes({ handled: [], relayedExcluded: [] }),
        ].flat(),
});

tours.add("test_webrtc_snooze_t2", {
    steps: () =>
        [
            openDebugPopup(),
            recordSnoozes(),
            waitPeersConnected([T1]),
            showOrderNotification(SNOOZED_ORDER),
            sayToAll(SHOWN),
            waitOrderNotificationClosed(SNOOZED_ORDER),
            waitMessageFrom([T1], DONE),
            // Over WebRTC: the relayed copy excludes it.
            checkSnoozes({ handled: [SNOOZED_ORDER], relayedExcluded: [true] }),
        ].flat(),
});

tours.add("test_webrtc_snooze_t3", {
    steps: () =>
        [
            openDebugPopup(),
            recordSnoozes(),
            showOrderNotification(SNOOZED_ORDER),
            sayToAll(SHOWN),
            waitOrderNotificationClosed(SNOOZED_ORDER),
            waitMessageFrom([T1], DONE),
            // Through the server only.
            checkSnoozes({ handled: [SNOOZED_ORDER], relayedExcluded: [false] }),
            relayOnly(CHECKED),
            openTab("Peers"),
            {
                content: "Check that there is no peer",
                trigger: ".modal div:contains(No peer yet.)",
            },
        ].flat(),
});
