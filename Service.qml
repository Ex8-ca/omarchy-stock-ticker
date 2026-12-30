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
  // Feed health. Two bad polls in a row raise the warning, so one blip does not.
  property int badPolls: 0
  property string problem: ""          // "", "down" or "stale"
  property var failedSymbols: []
  // Symbols without data stay on the strip in watchlist order, greyed, with the reason.
  property var order: []
  property var unsupported: []
  property string source: ""
  property string notice: ""          // why the selected source is failing, if it said
  property bool backup: false         // selected source failing, backups standing in
  readonly property var shown: order.map(s => quotes.find(q => q.s === s)
    || ({ s: s, note: unsupported.includes(s) ? "not on " + source : "no feed" }))
  property int busyTicks: 0
  readonly property string warning: {
    const newest = quotes.reduce((t, q) => Math.max(t, q.asOf || 0), 0)
    const when = newest ? Qt.formatDateTime(new Date(newest * 1000), "ddd HH:mm") : ""
    if (problem === "down") return "⚠ " + source + " feed " + (notice || "not working") + (when ? " — old prices from " + when : " — no prices")
    if (backup) return "⚠ " + source + " feed " + notice + " — showing backup prices"
    if (problem === "stale") return "⚠ " + source + " feed not updating — last trade " + when
    if (failedSymbols.length) return "⚠ No data: " + failedSymbols.slice(0, 3).join(", ") + (failedSymbols.length > 3 ? " +" + (failedSymbols.length - 3) : "")
    return ""
  }
  function notify(urgency, title, body) {
    Quickshell.execDetached(["notify-send", "-a", "Stock Ticker", "-u", urgency, title, body])
  }
  function setHealth(kind) {
    if (!kind) {
      badPolls = 0
      if (problem) notify("normal", "Stock feed recovered", "Prices are updating again.")
      problem = ""
      return
    }
    badPolls += 1
    if (badPolls < 2 || problem === kind) return
    problem = kind
    notify("critical", kind === "down" ? "Stock feed not working" : "Stock feed not updating",
      kind === "down" ? source + " is not returning data. Check your internet connection; the ticker keeps retrying."
                      : "The price feed has sent no new trades for over 20 minutes.")
  }
  function handle(text) {
    let r = null
    try { r = JSON.parse(text) } catch (e) {}
    if (!r || !Array.isArray(r.quotes)) { setHealth("down"); return }
    scheduleActive = r.active !== false
    if (!scheduleActive) {
      quotes = []; failedSymbols = []; order = []; backup = false; problem = ""; badPolls = 0
      return
    }
    // During an outage keep the last good prices, labelled as old.
    // Never leave another source's prices on screen after a switch.
    if (r.source !== source) { quotes = []; problem = ""; badPolls = 0 }
    source = r.source; notice = r.notice || ""
    order = r.order || []; unsupported = r.unsupported || []
    if (r.backup === true && !backup) notify("normal", source + " feed " + notice, "Showing prices from your backup sources.")
    backup = r.backup === true
    if (!r.feedDown) { quotes = r.quotes; failedSymbols = r.failed || [] }
    else if (!quotes.length) quotes = r.quotes
    if (r.wakeAt) {
      openTimer.interval = Math.max(1000, r.wakeAt * 1000 - Date.now())
      openTimer.restart()
    }
    setHealth(r.feedDown ? "down" : r.stale ? "stale" : "")
  }

  readonly property color upColor: "#3fb950"
  readonly property color downColor: "#f85149"
  function amount(value) {
    const text = value.toFixed(4)
    return text.endsWith("00") ? text.slice(0, -2) : text.endsWith("0") ? text.slice(0, -1) : text
  }
  // True while any symbol moved past the alert threshold; drives the strip flash.
  readonly property bool anyAlert: problem === "" && quotes.some(q => q.alert)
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
      onStreamFinished: if (!root.refreshPending) root.handle(text)
    }
    onExited: if (root.refreshPending) Qt.callLater(function() {
      root.refreshPending = false
      fetcher.running = true
    })
  }
  // One-off poll just after the market opens, between the minute ticks.
  Timer {
    id: openTimer
    onTriggered: root.refreshAfterSave()
  }
  Timer {
    id: refreshTimer
    interval: 60000; running: true; repeat: true
    onTriggered: {
      if (!fetcher.running) { root.busyTicks = 0; fetcher.running = true }
      // 100 symbols at the 15 s deadline finish within 4 ticks; beyond that it is hung.
      else if (++root.busyTicks >= 4) fetcher.running = false
    }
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
      visible: root.scheduleActive && (root.shown.length > 0 || root.warning !== "")

      Item {
        anchors.fill: parent
        clip: true

        Row {
          id: strip
          height: parent.height
          Repeater {
            model: root.shown.length ? 2 : 0   // two copies for a seamless loop
            Row {
              height: strip.height
              Repeater {
                model: root.shown
                Row {
                  required property var modelData
                  height: strip.height
                  spacing: Style.space(6)
                  leftPadding: Style.space(14)
                  // Grey with the day's change while closed; red/green 5-minute moves while open.
                  readonly property bool missing: modelData.p === undefined
                  // (greyed: no data from the selected source)
                  readonly property bool quiet: modelData.quiet === true
                  readonly property bool live: !missing && !quiet && modelData.live !== false && root.problem === ""
                  readonly property bool closed: modelData.live === false
                  readonly property var move: closed ? modelData.day : modelData.d5
                  readonly property var movePct: closed ? modelData.dayPct : modelData.pct5
                  readonly property bool up: move > 0
                  readonly property bool hasMove: move != null && movePct != null
                  readonly property bool alerting: live && modelData.alert === true
                  readonly property color alertColor: modelData.pctw >= 0 ? root.upColor : root.downColor
                  Rectangle {
                    // flashing highlight behind an alerting symbol
                    z: -1
                    anchors.fill: parent
                    visible: parent.alerting
                    color: Qt.rgba(parent.alertColor.r, parent.alertColor.g, parent.alertColor.b, 0.15 + 0.45 * root.alertLevel)
                  }
                  Text { anchors.verticalCenter: parent.verticalCenter; textFormat: Text.PlainText; text: modelData.s; color: parent.live ? Commons.Color.foreground : Commons.Color.muted; font { family: Style.font.family; pixelSize: Style.font.body; bold: true } }
                  Text { anchors.verticalCenter: parent.verticalCenter; visible: !parent.missing; text: parent.missing ? "" : root.amount(parent.modelData.p); color: parent.live ? Commons.Color.foreground : Commons.Color.muted; font { family: Style.font.family; pixelSize: Style.font.body } }
                  Text {
                    // which backup supplied this price: Y, A or F
                    visible: !!parent.modelData.via
                    anchors.verticalCenter: parent.verticalCenter
                    text: parent.modelData.via || ""
                    color: Commons.Color.muted
                    font { family: Style.font.family; pixelSize: Style.font.bodySmall }
                  }
                  Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: parent.missing ? parent.modelData.note
                      : parent.quiet ? "no trades since " + Qt.formatDateTime(new Date(parent.modelData.asOf * 1000), (Date.now() / 1000 - parent.modelData.asOf > 43200 ? "ddd HH:mm" : "HH:mm"))
                      : !parent.hasMove ? "—" : parent.move === 0 ? "0.00 (0.00%)"
                      : (parent.up ? "▲ " : "▼ ") + root.amount(Math.abs(parent.move)) + " (" + Math.abs(parent.movePct).toFixed(2) + "%)"
                    color: !parent.live || !parent.hasMove || parent.move === 0 ? Commons.Color.muted : parent.up ? root.upColor : root.downColor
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

        Rectangle {
          // Pinned over the left edge so the warning never scrolls away.
          visible: root.warning !== ""
          height: parent.height
          width: warningText.implicitWidth + Style.space(24)
          color: Commons.Color.background
          Text {
            id: warningText
            anchors.centerIn: parent
            textFormat: Text.PlainText
            text: root.warning
            color: root.downColor
            font { family: Style.font.family; pixelSize: Style.font.body; bold: true }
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
