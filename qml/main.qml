// The whole screen of the unit, see-through. Only the background and the touches are here; all the rest is
// drawn over it in C (core/page.c, core/draw.c). src/shell.cpp sets the properties.
import QtQuick 2.0

Item {
    id: plane
    width: 768; height: 1024

    property int safeX: 0
    property int safeY: 0
    property int safeWidth: 0
    property int safeHeight: 0
    property int freeY: 0                         // above it a banner of the unit covers the app
    property int hole: 0                          // 1: a picture is on the unit's video plane, behind this window
    property int mouseOnly: -1                    // 0: fingers come as touches, 1: as a mouse. Not known before the first one
    signal finger(int kind, int id, int x, int y) // 0 down, 1 up, 2 moved

    Rectangle {
        x: plane.safeX; y: plane.safeY; width: plane.safeWidth; height: plane.safeHeight
        color: "#0b0d12"
        visible: !plane.hole
    }
    MultiPointTouchArea {
        id: glass
        x: plane.safeX; y: plane.freeY; width: plane.safeWidth; height: plane.safeY + plane.safeHeight - plane.freeY
        enabled: plane.mouseOnly !== 1
        minimumTouchPoints: 1; maximumTouchPoints: 5
        function tell(kind, points) { for (var i = 0; i < points.length; i++) plane.finger(kind, points[i].pointId, Math.round(x + points[i].x), Math.round(y + points[i].y)); }
        onPressed: tell(0, touchPoints)
        onUpdated: tell(2, touchPoints)
        onReleased: tell(1, touchPoints)
        onCanceled: { for (var i = 0; i < touchPoints.length; i++) plane.finger(1, touchPoints[i].pointId, -1000, -1000); }   // braces: a bare "for" is a syntax error here
    }
    MouseArea {
        x: glass.x; y: glass.y; width: glass.width; height: glass.height
        enabled: plane.mouseOnly === 1; visible: enabled
        onPressed: plane.finger(0, 0, x + mouse.x, y + mouse.y)
        onPositionChanged: plane.finger(2, 0, x + mouse.x, y + mouse.y)
        onReleased: plane.finger(1, 0, x + mouse.x, y + mouse.y)
        onCanceled: plane.finger(1, 0, -1000, -1000)
    }
}
