import { registry } from "@web/core/registry";
import {
    T1,
    T2,
    T3,
    RELOAD_TIMEOUT,
    SERVER_BACK_TIMEOUT,
    announceAgain,
    backFromCacheAs,
    broadcast,
    checkConnectionKept,
    checkConnectionRestarted,
    checkPeers,
    checkSignaling,
    checkSnoozes,
    clearLogs,
    closeOrderNotification,
    connectAndSayHi,
    cutServer,
    leaveToCache,
    openDebugPopup,
    openTab,
    patchWebrtcForTests,
    reconnectServer,
    recordSnoozes,
    relayOnly,
    rememberIceCredentials,
    reloadAs,
    restartIce,
    deviceTour,
    sayToAll,
    showOrderNotification,
    waitAnnounceIgnored,
    waitIceRestarted,
    waitMessageFrom,
    waitNoPeer,
    waitOrderNotificationClosed,
    waitPeerLeft,
    waitPeersConnected,
} from "@point_of_sale/../tests/pos/tours/utils/webrtc_util";

patchWebrtcForTests();

const tours = registry.category("web_tour.tours");

// ----- test_webrtc_smaller_first ----- //

// Smaller id opened first: it sends the offer on the other's announce.
const SMALLER_FIRST_SIGNALING = {
    [T1]: [
        "sent announce to all",
        `received announce from ${T2} to all`,
        `sent offer to ${T2}`,
        `received answer from ${T2}`,
    ],
    [T2]: ["sent announce to all", `received offer from ${T1}`, `sent answer to ${T1}`],
};

tours.add(
    "test_webrtc_smaller_first_t1",
    deviceTour({ peers: [T2], hiAfter: [], signaling: SMALLER_FIRST_SIGNALING[T1] })
);
tours.add(
    "test_webrtc_smaller_first_t2",
    deviceTour({ peers: [T1], hiAfter: [T1], signaling: SMALLER_FIRST_SIGNALING[T2] })
);

// ----- test_webrtc_bigger_first ----- //

// Bigger id opened first: it announces back, so that the newcomer sends the offer.
tours.add(
    "test_webrtc_bigger_first_t2",
    deviceTour({
        peers: [T1],
        hiAfter: [],
        signaling: [
            "sent announce to all",
            `received announce from ${T1} to all`,
            `sent announce to ${T1}`,
            `received offer from ${T1}`,
            `sent answer to ${T1}`,
        ],
    })
);
tours.add(
    "test_webrtc_bigger_first_t1",
    deviceTour({
        peers: [T2],
        hiAfter: [T2],
        signaling: [
            "sent announce to all",
            `received announce from ${T2}`,
            `sent offer to ${T2}`,
            `received answer from ${T2}`,
        ],
    })
);

// ----- test_webrtc_three_devices ----- //

// Three devices opened in the order of their ids: each pair connects once.
const THREE_SIGNALING = {
    [T1]: [
        "sent announce to all",
        `received announce from ${T2} to all`,
        `sent offer to ${T2}`,
        `received answer from ${T2}`,
        `received announce from ${T3} to all`,
        `sent offer to ${T3}`,
        `received answer from ${T3}`,
    ],
    [T2]: [
        "sent announce to all",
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

tours.add(
    "test_webrtc_three_t1",
    deviceTour({ peers: [T2, T3], hiAfter: [], signaling: THREE_SIGNALING[T1] })
);
tours.add(
    "test_webrtc_three_t2",
    deviceTour({ peers: [T1, T3], hiAfter: [T1], signaling: THREE_SIGNALING[T2] })
);
tours.add(
    "test_webrtc_three_t3",
    deviceTour({ peers: [T1, T2], hiAfter: [T1, T2], signaling: THREE_SIGNALING[T3] })
);

// ----- test_webrtc_leave ----- //

// T2 leaves the PoS: T1 and T3 remove it and keep talking. "Bye" lets T2 leave
// once nothing it sent is on the way.
function stayingDeviceTour({ self, other, hiAfter }) {
    return {
        steps: () =>
            [
                openDebugPopup(),
                connectAndSayHi({ peers: [T2, other], hiAfter }),
                broadcast("Bye"),
                waitPeerLeft(T2, [other]),
                broadcast("Still here"),
                waitMessageFrom([other], "Still here"),
                // Leaving triggers no signaling: same as three devices that just connect.
                checkSignaling(THREE_SIGNALING[self]),
            ].flat(),
    };
}

tours.add("test_webrtc_leave_t1", stayingDeviceTour({ self: T1, other: T3, hiAfter: [] }));
tours.add("test_webrtc_leave_t2", {
    steps: () =>
        [
            openDebugPopup(),
            connectAndSayHi({ peers: [T1, T3], hiAfter: [T1] }),
            checkSignaling(THREE_SIGNALING[T2]),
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
                timeout: RELOAD_TIMEOUT,
            },
        ].flat(),
});
tours.add("test_webrtc_leave_t3", stayingDeviceTour({ self: T3, other: T1, hiAfter: [T1, T2] }));

// ----- test_webrtc_reload ----- //

// T2 reloads with a new id: T1 keeps only the new T2 (no ghost) and sends the offer again.
const T2_RELOADED = "device2b";

tours.add("test_webrtc_reload_t1", {
    steps: () =>
        [
            openDebugPopup(),
            connectAndSayHi({ peers: [T2], hiAfter: [] }),
            broadcast("Bye"),
            waitPeerLeft(T2, []),
            waitPeersConnected([T2_RELOADED], { timeout: RELOAD_TIMEOUT }),
            checkPeers([T2_RELOADED]),
            broadcast("Hi"),
            waitMessageFrom([T2_RELOADED], "Hi"),
            checkSignaling([
                "sent announce to all",
                `received announce from ${T2} to all`,
                `sent offer to ${T2}`,
                `received answer from ${T2}`,
                `received announce from ${T2_RELOADED} to all`,
                `sent offer to ${T2_RELOADED}`,
                `received answer from ${T2_RELOADED}`,
            ]),
        ].flat(),
});
tours.add("test_webrtc_reload_t2", {
    steps: () =>
        [
            openDebugPopup(),
            connectAndSayHi({ peers: [T1], hiAfter: [T1] }),
            checkSignaling([
                "sent announce to all",
                `received offer from ${T1}`,
                `sent answer to ${T1}`,
            ]),
            waitMessageFrom([T1], "Bye"),
            reloadAs(T2_RELOADED),
            // The logs start over with the page.
            openDebugPopup({ timeout: RELOAD_TIMEOUT }),
            connectAndSayHi({ peers: [T1], hiAfter: [] }),
            checkPeers([T1]),
            checkSignaling([
                "sent announce to all",
                `received offer from ${T1}`,
                `sent answer to ${T1}`,
            ]),
        ].flat(),
});

// ----- test_webrtc_back_forward_cache ----- //

// T2 leaves and comes back from the back/forward cache with a new id (T1 would
// ignore the old one's announce): T1 sends the offer again.
const T2_RESTORED = "device2b";

tours.add("test_webrtc_back_forward_cache_t1", {
    steps: () =>
        [
            openDebugPopup(),
            connectAndSayHi({ peers: [T2], hiAfter: [] }),
            broadcast("Bye"),
            waitPeerLeft(T2, []),
            waitPeersConnected([T2_RESTORED]),
            waitMessageFrom([T2_RESTORED], "Hi again"),
            checkPeers([T2_RESTORED]),
            broadcast("Hi again"),
            checkSignaling([
                "sent announce to all",
                `received announce from ${T2} to all`,
                `sent offer to ${T2}`,
                `received answer from ${T2}`,
                `received announce from ${T2_RESTORED} to all`,
                `sent offer to ${T2_RESTORED}`,
                `received answer from ${T2_RESTORED}`,
            ]),
        ].flat(),
});
tours.add("test_webrtc_back_forward_cache_t2", {
    steps: () =>
        [
            openDebugPopup(),
            connectAndSayHi({ peers: [T1], hiAfter: [T1] }),
            checkSignaling([
                "sent announce to all",
                `received offer from ${T1}`,
                `sent answer to ${T1}`,
            ]),
            waitMessageFrom([T1], "Bye"),
            leaveToCache(),
            waitNoPeer(),
            // The page keeps its logs: start over.
            clearLogs(),
            backFromCacheAs(T2_RESTORED),
            {
                content: "Wait for the announce to be sent again",
                trigger:
                    ".modal .o_webrtc_log[data-type='signal'][data-text='sent announce to all']",
            },
            waitPeersConnected([T1]),
            broadcast("Hi again"),
            waitMessageFrom([T1], "Hi again"),
            checkPeers([T1]),
            checkSignaling([
                "sent announce to all",
                `received offer from ${T1}`,
                `sent answer to ${T1}`,
            ]),
        ].flat(),
});

// ----- test_webrtc_announce_again_* ----- //

// `announcer` announces itself again: `receiver` keeps the connection (no offer,
// no announce back, no new channel).
function announceAgainTours({ announcer, receiver }) {
    const hiAfter = (self) => (self === T2 ? [T1] : []);
    const receiverSignaling = [
        `received announce from ${announcer} to all`,
        `ignored announce from ${announcer}: existing connection (connected)`,
    ];
    return {
        [announcer]: {
            steps: () =>
                [
                    openDebugPopup(),
                    connectAndSayHi({ peers: [receiver], hiAfter: hiAfter(announcer) }),
                    checkSignaling(SMALLER_FIRST_SIGNALING[announcer]),
                    waitMessageFrom([receiver], "Ready"),
                    clearLogs(),
                    announceAgain(),
                    waitMessageFrom([receiver], "Hi again"),
                    checkConnectionKept(receiver),
                    broadcast("Hi again"),
                    checkSignaling(["sent announce to all"]),
                ].flat(),
        },
        [receiver]: {
            steps: () =>
                [
                    openDebugPopup(),
                    connectAndSayHi({ peers: [announcer], hiAfter: hiAfter(receiver) }),
                    checkSignaling(SMALLER_FIRST_SIGNALING[receiver]),
                    clearLogs(),
                    broadcast("Ready"),
                    {
                        content: `Wait for the announce of ${announcer}`,
                        trigger: `.modal .o_webrtc_log[data-type='signal'][data-text='${receiverSignaling[0]}']`,
                    },
                    checkSignaling(receiverSignaling),
                    checkConnectionKept(announcer),
                    broadcast("Hi again"),
                    waitMessageFrom([announcer], "Hi again"),
                ].flat(),
        },
    };
}

// The bigger id announces itself again: the smaller one doesn't send a new offer.
const ANNOUNCE_AGAIN_BIGGER = announceAgainTours({ announcer: T2, receiver: T1 });
tours.add("test_webrtc_announce_again_bigger_t1", ANNOUNCE_AGAIN_BIGGER[T1]);
tours.add("test_webrtc_announce_again_bigger_t2", ANNOUNCE_AGAIN_BIGGER[T2]);

// The smaller id announces itself again: the bigger one doesn't announce back.
const ANNOUNCE_AGAIN_SMALLER = announceAgainTours({ announcer: T1, receiver: T2 });
tours.add("test_webrtc_announce_again_smaller_t1", ANNOUNCE_AGAIN_SMALLER[T1]);
tours.add("test_webrtc_announce_again_smaller_t2", ANNOUNCE_AGAIN_SMALLER[T2]);

// ----- test_webrtc_server_cut ----- //

// Both cut from the server: they keep talking, then come back, announce again and
// ignore each other's announce, keeping the connection.
function serverBackSignaling(other) {
    return [
        "sent announce to all",
        `received announce from ${other} to all`,
        `ignored announce from ${other}: existing connection (connected)`,
    ];
}

tours.add("test_webrtc_server_cut_t1", {
    steps: () =>
        [
            openDebugPopup(),
            connectAndSayHi({ peers: [T2], hiAfter: [] }),
            checkSignaling(SMALLER_FIRST_SIGNALING[T1]),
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
        ].flat(),
});
tours.add("test_webrtc_server_cut_t2", {
    steps: () =>
        [
            openDebugPopup(),
            connectAndSayHi({ peers: [T1], hiAfter: [T1] }),
            checkSignaling(SMALLER_FIRST_SIGNALING[T2]),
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
        ].flat(),
});

// ----- test_webrtc_ice_restart ----- //

// T1 restarts ICE twice: new ICE credentials, same connection and data channel.
// Checked by the credentials, not the path: on loopback, Chrome keeps the old one.
const restartSignaling = (texts) => [...texts, ...texts];

tours.add("test_webrtc_ice_restart_t1", {
    steps: () =>
        [
            openDebugPopup(),
            connectAndSayHi({ peers: [T2], hiAfter: [] }),
            checkSignaling(SMALLER_FIRST_SIGNALING[T1]),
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
tours.add("test_webrtc_ice_restart_t2", {
    steps: () =>
        [
            openDebugPopup(),
            connectAndSayHi({ peers: [T1], hiAfter: [T1] }),
            checkSignaling(SMALLER_FIRST_SIGNALING[T2]),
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

// ----- test_webrtc_alone ----- //

// A device alone: it announces itself, and has nobody to talk to.
tours.add("test_webrtc_alone", {
    steps: () =>
        [
            openDebugPopup(),
            openTab("Logs"),
            {
                content: "Wait for the announce to be sent",
                trigger:
                    ".modal .o_webrtc_log[data-type='signal'][data-text='sent announce to all']",
            },
            openTab("Peers"),
            {
                content: "Check that there is no peer",
                trigger: ".modal div:contains(No peer yet.)",
            },
            openTab("Actions"),
            {
                content: 'Check that "Hi" can\'t be broadcast',
                trigger: ".modal button.control-button:contains(Broadcast):disabled",
            },
            broadcast("Hi"),
            openTab("Logs"),
            {
                content: "Check that no message was sent or received",
                trigger: ".modal:has(.o_webrtc_log):not(:has(.o_webrtc_log[data-type='message']))",
            },
            checkSignaling(["sent announce to all"]),
        ].flat(),
});

// ----- test_webrtc_snooze ----- //

// T1 and T2 connected over WebRTC, T3 without WebRTC: the notification of an
// order closed on T1 closes on T2 over WebRTC and on T3 through the server,
// each handling it once.
const SNOOZED_ORDER = 4242;
// Shown on the device: T1 can close it
const SHOWN = "Shown";
// Relayed by T1 after the snooze: the relayed snooze arrived before it
const DONE = "Done";
// Relayed by T3 once checked: T1's own relayed snooze arrived before it
const CHECKED = "Checked";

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
