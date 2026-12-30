import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons

// Headless service that hosts one ticker strip per screen, stacked just under the bar.
Item {
  id: root

  // Injected by the Omarchy shell host
  property var shell: null
  property var manifest: null
  property var pluginRegistry: null
  property bool refreshPending: false

  function refreshAfterSave() {
    if (fetcher.running) refreshPending = true
    else fetcher.running = true
    refreshTimer.restart()
  }

  SettingsWindow {
    id: settingsWindow
    onSaved: root.refreshAfterSave()
  }

  ShellIpc {
    target: "io.github.ex8-ca.stock-ticker-panel"
    function settings(): void { settingsWindow.open() }
  }

  property var quotes: []
  property bool scheduleActive: true   // false outside the configured schedule; hides the strip
  readonly property color upColor: "#3fb950"
  readonly property color downColor: "#f85149"
  function amount(value) {
    const text = value.toFixed(4)
    return text.endsWith("00") ? text.slice(0, -2) : text.endsWith("0") ? text.slice(0, -1) : text
  }
  // True while any symbol moved past the alert threshold; drives the strip flash.
  readonly property bool anyAlert: quotes.some(q => q.alert)
  readonly property int alertWindowMin: quotes.length && quotes[0].win ? quotes[0].win : 15
  property real flash: 0   // 0..1 pulse, animated below
  SequentialAnimation on flash {
    running: root.anyAlert && !Style.reduceMotion
    loops: Animation.Infinite
    NumberAnimation { from: 0; to: 1; duration: 500; easing.type: Easing.InOutSine }
    NumberAnimation { from: 1; to: 0; duration: 500; easing.type: Easing.InOutSine }
    onStopped: root.flash = 0
  }
  readonly property real alertLevel: Style.reduceMotion ? (anyAlert ? 0.6 : 0) : flash
  readonly property int stripHeight: Math.round(Style.font.body * 1.8)

  Process {
    id: fetcher
    command: ["python3", decodeURIComponent(Qt.resolvedUrl("fetch.py").toString().replace(/^file:\/\//, ""))]
    stdout: StdioCollector {
      onStreamFinished: {
        if (root.refreshPending) return
        try {
          const r = JSON.parse(text)
          root.scheduleActive = r.active !== false
          if (!root.scheduleActive) root.quotes = []
          else if (r.quotes && r.quotes.length) root.quotes = r.quotes
        } catch (e) {}
      }
    }
    onExited: if (root.refreshPending) Qt.callLater(function() {
      root.refreshPending = false
      fetcher.running = true
    })
  }
  Timer {
    id: refreshTimer
    interval: 60000; running: true; repeat: true
    onTriggered: if (!fetcher.running) fetcher.running = true
  }
  Component.onCompleted: fetcher.running = true

  Variants {
    model: Quickshell.screens
    PanelWindow {
      required property var modelData
      screen: modelData
      anchors { top: true; left: true; right: true }
      implicitHeight: root.stripHeight
      exclusiveZone: root.stripHeight   // the compositor stacks it under the bar's zone
      color: Qt.rgba(Commons.Color.background.r, Commons.Color.background.g, Commons.Color.background.b, 0.9)
      WlrLayershell.namespace: "omarchy-stock-ticker"
      WlrLayershell.layer: WlrLayer.Top
      visible: root.quotes.length > 0

      Item {
        anchors.fill: parent
        clip: true

        Row {
          id: strip
          height: parent.height
          Repeater {
            model: root.quotes.length ? 2 : 0   // two copies for a seamless loop
            Row {
              height: strip.height
              Repeater {
                model: root.quotes
                Row {
                  required property var modelData
                  height: strip.height
                  spacing: Style.space(6)
                  leftPadding: Style.space(14)
                  readonly property bool up: modelData.d5 > 0
                  readonly property bool hasMove: modelData.d5 != null && modelData.pct5 != null
                  readonly property bool alerting: modelData.alert === true
                  readonly property color alertColor: modelData.pctw >= 0 ? root.upColor : root.downColor
                  Rectangle {
                    // flashing highlight behind an alerting symbol
                    z: -1
                    anchors.fill: parent
                    visible: parent.alerting
                    color: Qt.rgba(parent.alertColor.r, parent.alertColor.g, parent.alertColor.b, 0.15 + 0.45 * root.alertLevel)
                  }
                  Text { anchors.verticalCenter: parent.verticalCenter; textFormat: Text.PlainText; text: modelData.s; color: Commons.Color.foreground; font { family: Style.font.family; pixelSize: Style.font.body; bold: true } }
                  Text { anchors.verticalCenter: parent.verticalCenter; text: root.amount(parent.modelData.p); color: Commons.Color.muted; font { family: Style.font.family; pixelSize: Style.font.body } }
                  Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: !parent.hasMove ? "—" : parent.modelData.d5 === 0 ? "0.00 (0.00%)"
                      : (parent.up ? "▲ " : "▼ ") + root.amount(Math.abs(parent.modelData.d5)) + " (" + Math.abs(parent.modelData.pct5).toFixed(2) + "%)"
                    color: !parent.hasMove || parent.modelData.d5 === 0 ? Commons.Color.muted : parent.up ? root.upColor : root.downColor
                    font { family: Style.font.family; pixelSize: Style.font.body }
                  }
                  Text {
                    visible: alerting
                    anchors.verticalCenter: parent.verticalCenter
                    text: "⚠ " + (modelData.pctw >= 0 ? "+" : "−") + Math.abs(modelData.pctw).toFixed(1) + "% / " + root.alertWindowMin + "m"
                    color: alertColor
                    font { family: Style.font.family; pixelSize: Style.font.body; bold: true }
                  }
                }
              }
            }
          }
          readonly property real scrollWidth: !Style.reduceMotion && children.length > 1 ? children[0].width : 0
          // XAnimator snapshots its bounds at start. Wait for layout and the
          // endpoint bindings to settle, including after watchlist changes.
          onScrollWidthChanged: Qt.callLater(syncScroll)
          function syncScroll() {
            if (scrollWidth > 0) scroll.restart()
            else {
              scroll.stop()
              x = 0
            }
          }

          // Keep scrolling on the render thread while the shell handles focus changes.
          XAnimator {
            id: scroll
            target: strip
            from: 0; to: -strip.scrollWidth
            duration: Math.max(1000, strip.scrollWidth * 18)
            loops: Animation.Infinite
          }
        }

        TapHandler {
          acceptedButtons: Qt.RightButton
          onTapped: settingsWindow.open(modelData)
        }
      }
    }
  }
}
