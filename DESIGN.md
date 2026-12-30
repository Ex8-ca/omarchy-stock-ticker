---
version: alpha
name: Stock Ticker Settings
description: A compact, native Omarchy form for the existing ticker configuration.
colors:
  primary: "#cacccc"
  background: "#101315"
typography:
  body:
    fontFamily: monospace
    fontSize: 12px
  heading:
    fontFamily: monospace
    fontSize: 16px
    fontWeight: 700
spacing:
  field: 6px
  group: 14px
components:
  settings-panel:
    backgroundColor: "{colors.background}"
    textColor: "{colors.primary}"
    width: 840px
---

## Overview

Draw on [Omarchy Markets' settings panel](https://github.com/CostaFot/omarchy-markets/blob/main/assets/screenshots/settings.png): compact form, bordered toggle, muted field hints, and a clear Save/Cancel footer. Reimplement the interaction for the ticker; do not import its source, screenshots, provider options, or assets.

## Colors

The token values are Omarchy fallback examples. At runtime use `Color.popups` and the shell's native focus, muted, and urgent roles so the panel follows theme changes.

## Typography

Use `Style.font` for the heading, body, and helper text. Use visible field labels and plain text for user-entered values.

## Layout

A normal floating window, so other windows stay usable. Two columns (one when narrow): Watchlist and Data source on the left, Schedule and Move alerts on the right. Keep the footer reachable when content grows or the window shrinks. Right-click the strip to open the panel; provide an IPC command for when the strip is hidden or has no quotes. Tab follows the form, Escape cancels, and Ctrl+Enter saves.

## Components

Use native Omarchy inputs, toggle, and buttons. The GUI edits the same `stock-ticker.json` as the terminal UI and preserves unknown keys. Empty watchlists keep the built-in defaults. Draft values do not affect the strip until Save succeeds. Show validation and write errors in place without discarding the draft; refresh quotes after a successful save even when the strip was hidden.

## Do's and Don'ts

Use explicit Save/Cancel instead of autosaving. Keep the current fetch cadence and quote calculation. Do not make a network request just to open or edit settings.
