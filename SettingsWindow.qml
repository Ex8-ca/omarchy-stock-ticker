import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.Commons as Commons
import qs.Ui as Ui

FloatingWindow {
  id: window
  title: "Stock Ticker settings"

  signal saved()
  readonly property color ink: Commons.Color.popups.text
  readonly property color muted: Qt.darker(ink, 1.35)
  readonly property bool busy: operation !== ""
  property string operation: ""
  property Item restoreFocus: null
  property string revision: ""
  property var days: []
  property string source: "yahoo"
  property var savedKeys: []
  property bool useBackups: false
  property string payload: ""
  property bool scheduled: false
  property bool loaded: false
  property string error: ""
  readonly property var dayCodes: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
  readonly property url helper: Qt.resolvedUrl("settings.py")

  color: "transparent"
  visible: false
  implicitWidth: Math.min(Commons.Style.space(840), screen ? screen.width - Commons.Style.space(16) : 840)
  implicitHeight: Math.min(
    heading.implicitHeight + intro.implicitHeight + (loaded ? form.implicitHeight : 0)
      + footer.implicitHeight + shortcuts.implicitHeight + (statusLabel.visible ? statusLabel.implicitHeight : 0)
      + layout.spacing * (statusLabel.visible ? 5 : 4) + Commons.Style.space(34),
    screen ? screen.height - Commons.Style.space(68) : 700)
  // A fixed size makes the compositor float it at full size instead of tiling it small.
  minimumSize: Qt.size(implicitWidth, implicitHeight)
  maximumSize: minimumSize
  // Closed by the window manager: reset, or open() would think it is still up.
  onClosed: visible = false

  function open(onScreen) {
    if (visible || busy) return
    screen = onScreen || null
    visible = true
    loaded = false
    error = ""
    scroll.contentItem.contentY = 0
    run("read", [])
  }

  function cancel() {
    if (!busy) visible = false
  }

  function save() {
    if (!loaded || busy || symbols.inputMethodComposing || start.inputMethodComposing
        || end.inputMethodComposing || threshold.inputMethodComposing || duration.inputMethodComposing) return
    restoreFocus = [symbols, start, end, threshold, duration].find(item => item.activeFocus) || symbols
    error = ""
    payload = JSON.stringify({ revision, symbols: symbols.text, scheduled, source, useBackups,
      keys: { alpacaKeyId: alpacaId.text, alpacaSecret: alpacaSecret.text, finnhubKey: finnhubKey.text },
      start: start.text, end: end.text, days, alertPercent: threshold.text,
      alertWindowMinutes: duration.text })
    run("save", [])
  }

  function run(action, args) {
    operation = action
    bridge.exec(["python3", decodeURIComponent(helper.toString().replace(/^file:\/\//, "")), action, ...args])
  }

  function finish(action, reply) {
    operation = ""
    if (reply.error) {
      error = reply.error
      if (action === "save" && restoreFocus) restoreFocus.forceActiveFocus()
    } else if (action === "read" && reply.form) {
      const form = reply.form
      revision = form.revision
      source = form.source
      useBackups = form.useBackups
      savedKeys = form.savedKeys
      alpacaId.text = ""; alpacaSecret.text = ""; finnhubKey.text = ""
      symbols.text = form.symbols
      scheduled = form.scheduled
      start.text = form.start
      end.text = form.end
      days = form.days
      threshold.text = form.alertPercent
      duration.text = form.alertWindowMinutes
      loaded = true
      symbols.forceActiveFocus()
    } else if (action === "save" && reply.saved) {
      visible = false
      saved()
    } else {
      error = strings.t("helperError")
    }
  }

  Process {
    id: bridge
    stdinEnabled: true
    onStarted: if (window.operation === "save") { write(window.payload + "\n"); window.payload = "" }
    stdout: StdioCollector {
      id: response
      onStreamFinished: {
        if (!window.busy) return
        let reply
        try { reply = JSON.parse(text) }
        catch (_) { reply = { error: strings.t("helperError") } }
        window.finish(window.operation, reply)
      }
    }
    onExited: function(exitCode) {
      if (exitCode !== 0 && window.busy) window.finish(window.operation, { error: strings.t("helperError") })
    }
  }

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  component FieldLabel: Text {
    color: window.ink
    textFormat: Text.PlainText
    wrapMode: Text.WordWrap
    font.family: Commons.Style.font.family
    font.pixelSize: Commons.Style.font.body
  }

  component Heading: FieldLabel {
    font.bold: true
    font.pixelSize: Commons.Style.font.subtitle
  }

  component Hint: FieldLabel {
    color: window.muted
    font.pixelSize: Commons.Style.font.bodySmall
  }

  component Field: Ui.TextField {
    foreground: window.ink
    activeFocusOnTab: true
    selectByMouse: true
    onActiveFocusChanged: if (activeFocus) window.reveal(this)
  }

  function reveal(item) {
    if (!scroll.contentItem || !form.visible) return
    const scroller = scroll.contentItem
    const y = item.mapToItem(form, 0, 0).y
    if (y < scroller.contentY) scroller.contentY = y
    else if (y + item.height > scroller.contentY + scroller.height)
      scroller.contentY = y + item.height - scroller.height
  }

  Shortcut { sequence: "Escape"; onActivated: window.cancel() }
  Shortcut { sequence: "Ctrl+Return"; onActivated: window.save() }
  Shortcut { sequence: "Ctrl+Enter"; onActivated: window.save() }

  Rectangle {
    anchors.fill: parent
    color: Commons.Color.popups.background
    border.color: Commons.Color.popups.border
    border.width: 1
    LayoutMirroring.enabled: Commons.I18n.rightToLeft
    LayoutMirroring.childrenInherit: true

    ColumnLayout {
      id: layout
      anchors.fill: parent
      anchors.margins: Commons.Style.space(16)
      spacing: Commons.Style.space(10)

      Heading {
        id: heading
        text: strings.t("title")
        font.pixelSize: Commons.Style.font.heading
        Layout.fillWidth: true
      }
      Hint { id: intro; text: strings.t("intro"); Layout.fillWidth: true }

      QQC.ScrollView {
        id: scroll
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        contentWidth: availableWidth
        QQC.ScrollBar.horizontal.policy: QQC.ScrollBar.AlwaysOff

        GridLayout {
          id: form
          width: scroll.availableWidth
          columns: width >= Commons.Style.space(640) ? 2 : 1
          uniformCellWidths: true
          columnSpacing: Commons.Style.space(20)
          rowSpacing: Commons.Style.space(10)
          enabled: window.loaded && !window.busy
          visible: window.loaded

          ColumnLayout {
          Layout.fillWidth: true
          Layout.alignment: Qt.AlignTop
          spacing: Commons.Style.space(5)

          Heading { text: strings.t("watchlist"); Layout.fillWidth: true }
          // Wraps, so the whole watchlist is visible without sideways scrolling.
          QQC.TextArea {
            id: symbols
            Accessible.name: strings.t("watchlist")
            placeholderText: strings.t("symbolsPlaceholder")
            placeholderTextColor: window.muted
            wrapMode: TextEdit.Wrap
            selectByMouse: true
            color: window.ink
            selectionColor: Commons.Style.selectionFillFor(window.ink, Commons.Color.accent)
            selectedTextColor: window.ink
            font.family: Commons.Style.font.family
            font.pixelSize: Commons.Style.font.body
            padding: Commons.Style.space(8)
            background: Rectangle {
              color: "transparent"
              border.color: symbols.activeFocus ? Commons.Color.accent : Commons.Color.popups.border
              border.width: 1
              radius: Commons.Style.cornerRadius
            }
            Keys.onTabPressed: nextItemInFocusChain(true).forceActiveFocus()
            Keys.onBacktabPressed: nextItemInFocusChain(false).forceActiveFocus()
            onActiveFocusChanged: if (activeFocus) window.reveal(this)
            Layout.fillWidth: true
          }
          Hint { text: strings.t("symbolsHint"); Layout.fillWidth: true }

          Heading { text: strings.t("source"); Layout.fillWidth: true; Layout.topMargin: Commons.Style.space(8) }
          Flow {
            Layout.fillWidth: true
            spacing: Commons.Style.space(4)
            Repeater {
              model: [{ id: "yahoo", name: "Yahoo" }, { id: "alpaca", name: "Alpaca" }, { id: "finnhub", name: "Finnhub" }]
              Ui.Button {
                required property var modelData
                text: modelData.name
                bordered: true
                focusable: true
                selected: window.source === modelData.id
                foreground: window.ink
                Accessible.role: Accessible.RadioButton
                Accessible.name: text
                Accessible.checked: selected
                onClicked: window.source = modelData.id
                onActiveFocusChanged: if (activeFocus) window.reveal(this)
              }
            }
          }
          Hint { text: strings.t("sourceHint"); Layout.fillWidth: true }
          Ui.Toggle {
            label: strings.t("backups")
            description: strings.t("backupsHint")
            foreground: window.ink
            checked: window.useBackups
            Layout.fillWidth: true
            Accessible.role: Accessible.CheckBox
            Accessible.name: label
            Accessible.checked: checked
            onClicked: window.useBackups = !window.useBackups
            onActiveFocusChanged: if (activeFocus) window.reveal(this)
          }
          Field {
            id: alpacaId
            password: true
            placeholderText: strings.t("alpacaId") + (window.savedKeys.includes("alpacaKeyId") ? strings.t("keySaved") : "")
            Accessible.name: strings.t("alpacaId")
            Layout.fillWidth: true
          }
          Field {
            id: alpacaSecret
            password: true
            placeholderText: strings.t("alpacaSecret") + (window.savedKeys.includes("alpacaSecret") ? strings.t("keySaved") : "")
            Accessible.name: strings.t("alpacaSecret")
            Layout.fillWidth: true
          }
          Field {
            id: finnhubKey
            password: true
            placeholderText: strings.t("finnhubKey") + (window.savedKeys.includes("finnhubKey") ? strings.t("keySaved") : "")
            Accessible.name: strings.t("finnhubKey")
            Layout.fillWidth: true
          }

          }

          ColumnLayout {
          Layout.fillWidth: true
          Layout.alignment: Qt.AlignTop
          spacing: Commons.Style.space(5)

          Ui.Toggle {
            label: strings.t("schedule")
            description: strings.t("scheduleHint")
            foreground: window.ink
            checked: window.scheduled
            Layout.fillWidth: true
            Accessible.role: Accessible.CheckBox
            Accessible.name: label
            Accessible.checked: checked
            onClicked: window.scheduled = !window.scheduled
            onActiveFocusChanged: if (activeFocus) window.reveal(this)
          }

          GridLayout {
            visible: window.scheduled
            columns: 2
            uniformCellWidths: true
            rowSpacing: Commons.Style.space(4)
            columnSpacing: Commons.Style.space(10)
            Layout.fillWidth: true
            FieldLabel { text: strings.t("start"); Layout.fillWidth: true }
            FieldLabel { text: strings.t("end"); Layout.fillWidth: true }
            Field {
              id: start
              Accessible.name: strings.t("start")
              maximumLength: 5
              Layout.fillWidth: true
            }
            Field {
              id: end
              Accessible.name: strings.t("end")
              maximumLength: 5
              Layout.fillWidth: true
            }
          }
          Hint {
            visible: window.scheduled
            text: strings.t("timeHint")
            Layout.fillWidth: true
          }
          Flow {
            visible: window.scheduled
            Layout.fillWidth: true
            spacing: Commons.Style.space(4)
            Repeater {
              model: window.dayCodes
              Ui.Button {
                required property string modelData
                text: strings.t(modelData)
                bordered: true
                focusable: true
                selected: window.days.includes(modelData)
                horizontalPadding: Commons.Style.space(7)
                foreground: window.ink
                Accessible.role: Accessible.CheckBox
                Accessible.name: text
                Accessible.checked: selected
                onClicked: window.days = selected ? window.days.filter(day => day !== modelData)
                                                  : [...window.days, modelData]
                onActiveFocusChanged: if (activeFocus) window.reveal(this)
              }
            }
          }

          Heading {
            text: strings.t("alerts")
            Layout.fillWidth: true
            Layout.topMargin: Commons.Style.space(8)
          }
          GridLayout {
            columns: 2
            uniformCellWidths: true
            rowSpacing: Commons.Style.space(4)
            columnSpacing: Commons.Style.space(10)
            Layout.fillWidth: true
            FieldLabel { text: strings.t("threshold"); Layout.fillWidth: true }
            FieldLabel { text: strings.t("duration"); Layout.fillWidth: true }
            Field {
              id: threshold
              Accessible.name: strings.t("threshold")
              maximumLength: 24
              Layout.fillWidth: true
            }
            Field {
              id: duration
              Accessible.name: strings.t("duration")
              maximumLength: 24
              Layout.fillWidth: true
            }
          }
          Hint { text: strings.t("alertsHint"); Layout.fillWidth: true }
          }
        }
      }

      FieldLabel {
        id: statusLabel
        visible: window.busy || window.error !== ""
        text: window.error || strings.t(window.operation === "save" ? "saving" : "loading")
        color: window.error ? Commons.Color.urgent : window.muted
        Layout.fillWidth: true
      }
      RowLayout {
        id: footer
        spacing: Commons.Style.space(5)
        Ui.Button {
          text: strings.t("save")
          focusable: true
          bordered: true
          foreground: window.ink
          enabled: window.loaded && !window.busy
          opacity: enabled ? 1 : 0.5
          Accessible.role: Accessible.Button
          Accessible.name: text
          onClicked: window.save()
        }
        Ui.Button {
          text: strings.t("cancel")
          focusable: true
          foreground: window.ink
          enabled: !window.busy
          Accessible.role: Accessible.Button
          Accessible.name: text
          onClicked: window.cancel()
        }
      }
      Hint { id: shortcuts; text: strings.t("shortcuts"); Layout.fillWidth: true }
    }
  }
}
