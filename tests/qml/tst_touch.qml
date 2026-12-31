// The window's own QML file, loaded for real and touched. In a car it once did not load because of a syntax error, and no finger arrived:
// the emulator's stories hand fingers over in C and never read this file.
// QT_QPA_PLATFORM=offscreen qmltestrunner-qt5 -input tests/qml
import QtQuick 2.0
import QtTest 1.0

Item {
    width: 768; height: 1024
    property var got: []
    Loader { id: load; anchors.fill: parent; source: "../../qml/main.qml" }
    Connections { target: load.item; ignoreUnknownSignals: true; onFinger: got.push([kind, id, x, y].join(" ")) }

    TestCase {
        name: "touch"; when: windowShown
        function init() { got = []; }
        function test_1_loads() { compare(load.status, Loader.Ready); }
        function place(mouse) { var p = load.item; p.mouseOnly = mouse; p.safeX = 10; p.safeY = 56; p.safeWidth = 748; p.safeHeight = 856; p.freeY = 56; }
        function test_2_one_finger() {
            place(0);
            var t = touchEvent(load.item);
            t.press(1, load.item, 100, 200).commit(); t.move(1, load.item, 160, 260).commit(); t.release(1, load.item, 160, 260).commit();
            verify(got.length >= 3, got.join(", "));
            compare(got[0].split(" ")[0], "0"); compare(got[0].split(" ").slice(2).join(" "), "100 200");
            compare(got[got.length - 1].split(" ")[0], "1"); compare(got[got.length - 1].split(" ").slice(2).join(" "), "160 260");
        }
        function test_3_two_fingers() {
            place(0);
            var t = touchEvent(load.item);
            t.press(1, load.item, 100, 200).commit(); t.stationary(1).press(2, load.item, 400, 500).commit(); t.release(1, load.item, 100, 200).release(2, load.item, 400, 500).commit();
            var downs = got.filter(function(g) { return g[0] === "0"; }), ups = got.filter(function(g) { return g[0] === "1"; });
            compare(downs.length, 2, got.join(", ")); compare(ups.length, 2, got.join(", "));
            verify(downs[0].split(" ")[1] !== downs[1].split(" ")[1], "each with a number of its own");
        }
        function test_4_mouse() {
            place(1);
            mousePress(load.item, 300, 400); mouseRelease(load.item, 300, 400);
            compare(got.join(", "), "0 0 300 400, 1 0 300 400");
        }
        function test_5_first_event_a_mouse() {        // not known yet: the touch area takes a mouse as well
            place(-1);
            mousePress(load.item, 300, 400); mouseRelease(load.item, 300, 400);
            verify(got.length >= 2, got.join(", "));
        }
    }
}
