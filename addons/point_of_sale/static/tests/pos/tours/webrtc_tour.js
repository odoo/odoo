import { registry } from "@web/core/registry";
import {
    T1,
    T2,
    T3,
    broadcast,
    checkConnectionRestarted,
    checkPeers,
    checkSignaling,
    clearLogs,
    closeOrderNotification,
    leavePos,
    patchWebrtcForTests,
    rememberIceCredentials,
    restartIce,
    showOrderNotification,
    waitCandidates,
    waitIceRestarted,
    waitMessageFrom,
    waitOrderNotificationClosed,
    waitPeerLeft,
    waitPeersConnected,
    waitPeersUnreachable,
} from "@point_of_sale/../tests/pos/tours/utils/webrtc_util";

patchWebrtcForTests();

const tours = registry.category("web_tour.tours");

// ----- test_webrtc_devices ----- //

// Opened in the order T2, T1, T3: T2 (bigger id, already open) announces back to T1, which
// sends the offer; T1 and T2 (smaller ids, already open) send their offer to T3.
const DEVICES_SIGNALING = {
    [T1]: [
        "sent announce to all",
        `${T2}: received announce`,
        `${T2}: sent offer`,
        `${T2}: received answer`,
        `${T3}: received announce to all`,
        `${T3}: sent offer`,
        `${T3}: received answer`,
    ],
    [T2]: [
        "sent announce to all",
        `${T1}: received announce to all`,
        `${T1}: sent announce`,
        `${T1}: received offer`,
        `${T1}: sent answer`,
        `${T3}: received announce to all`,
        `${T3}: sent offer`,
        `${T3}: received answer`,
    ],
    [T3]: [
        "sent announce to all",
        `${T1}: received offer`,
        `${T1}: sent answer`,
        `${T2}: received offer`,
        `${T2}: sent answer`,
    ],
};

// Then T2 leaves the PoS (page hidden): T1 and T3 remove it and keep talking. "Bye" lets T2 leave
// once nothing it sent is on the way.
function stayingDeviceSteps({ self, other }) {
    return [
        waitPeersConnected([T2, other]),
        waitCandidates([T2, other]),
        broadcast("Bye"),
        waitPeerLeft(T2, [other]),
        // Leaving triggers no signaling.
        checkSignaling(DEVICES_SIGNALING[self]),
    ].flat();
}

// Then T1 (smaller id) restarts ICE on its connection to T3: new ICE credentials, same
// connection and data channel. Checked by the credentials, not the path: on loopback,
// Chrome keeps the old one.
const READY = "Ready"; // T3 remembered its ICE credentials: T1 can restart ICE
const RESTARTED = "Restarted"; // said by both after the restart

tours.add("test_webrtc_devices_t1", {
    steps: () =>
        [
            stayingDeviceSteps({ self: T1, other: T3 }),
            waitMessageFrom([T3], READY),
            clearLogs(),
            rememberIceCredentials(T3),
            restartIce(T3),
            waitIceRestarted(T3),
            broadcast(RESTARTED),
            waitMessageFrom([T3], RESTARTED),
            // One count for all the connections of T1: attempts 1 and 2 for T2 and T3.
            checkConnectionRestarted(T3, ["restarting (attempt 3)"]),
            checkSignaling([`${T3}: sent offer`, `${T3}: received answer`]),
        ].flat(),
});
tours.add("test_webrtc_devices_t2", {
    steps: () =>
        [
            waitPeersConnected([T1, T3]),
            waitCandidates([T1, T3]),
            checkSignaling(DEVICES_SIGNALING[T2]),
            waitMessageFrom([T1, T3], "Bye"),
            leavePos(),
        ].flat(),
});
tours.add("test_webrtc_devices_t3", {
    steps: () =>
        [
            stayingDeviceSteps({ self: T3, other: T1 }),
            clearLogs(),
            rememberIceCredentials(T1),
            broadcast(READY),
            waitMessageFrom([T1], RESTARTED),
            waitIceRestarted(T1),
            broadcast(RESTARTED),
            // The number of T1's restart offer.
            checkConnectionRestarted(T1, ["answering restart (attempt 3)"]),
            checkSignaling([`${T1}: received offer`, `${T1}: sent answer`]),
        ].flat(),
});

// ----- test_webrtc_snooze ----- //

// T1 with WebRTC, T3 without: the notification of an order closed on T1 closes
// on T3 through the server.
const SNOOZED_ORDER = 4242;

const SHOWN = "Shown"; // shown on T3: T1 can close it

tours.add("test_webrtc_snooze_t1", {
    steps: () =>
        [
            showOrderNotification(SNOOZED_ORDER),
            // Relayed after T3's announce: T1 knows T3, its snooze goes to T3 through the server.
            waitMessageFrom([T3], SHOWN),
            closeOrderNotification(SNOOZED_ORDER),
            waitOrderNotificationClosed(SNOOZED_ORDER),
        ].flat(),
});

tours.add("test_webrtc_snooze_t3", {
    steps: () =>
        [
            // Without WebRTC: a broadcast before hearing from T1 is dropped.
            waitPeersUnreachable([T1]),
            showOrderNotification(SNOOZED_ORDER),
            broadcast(SHOWN, { relay: true }),
            waitOrderNotificationClosed(SNOOZED_ORDER),
            checkPeers([]),
        ].flat(),
});
