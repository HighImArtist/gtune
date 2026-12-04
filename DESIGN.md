# GTune design

## Direction

A peripheral-control app laid out like Logitech G HUB, without its branding: a home screen with the
devices, then per device an icon rail, a settings panel on the left and the device itself on a lit
stage on the right. One neutral dark world, flat panels, square corners, and a single cyan for
selection and the primary action. Used at a desk in a dim room next to games, so dark is chosen
from the use scene, not by category.

## References

- Layout language: G HUB (home with the devices side by side, back arrow, profile name top centre,
  icon rail, left settings panel with underlined tabs, device on a spotlight with callouts, DPI rail
  with stage markers, EQ curve). Observed from memory of the product; no images, logos or fonts of
  it are reused.
- Device pictures: painted by GTune (`ui/g502.py`, `ui/prox.py`, helpers in `ui/paint.py`). The mouse's
  outlines follow the proportions of Logitech's G502 HERO product photos; the
  headset's shapes are drawn from the side view in its setup guide. Materials, light, shadow and texture are
  GTune's own. No photo is shipped and the mark on both devices is a plain letter, not the logo.
- Primary system for the surface ramp: the Composio DESIGN.md from the awesome-design-md collection:
  near-black floor, charcoal surfaces a step up, hairline borders, one electric accent.
- Craft rules: Impeccable craft floor (contrast, states, focus, no glyph icons, no eyebrow labels).

## Tokens (`gtune/ui/theme.py`)

| Role | Value |
| --- | --- |
| Floor / deep chrome | `#111214` / `#0a0a0b` |
| Panel / raised / strong | `#17181a` / `#202124` / `#2c2d31` |
| Hairline / strong hairline | `#26272b` / `#3a3b40` |
| Spotlight (stage, home tiles) | `#2c2e33` fading to nothing |
| Ink / body / muted | `#f4f5f6` / `#b9bcc2` / `#8a8d94` |
| Accent / hover / pressed / on-accent | `#00b8fc` / `#4dd0ff` / `#0096cf` / `#00141c` |
| Sniper stage, warnings | `#ffad33` |
| Success / danger | `#35d07f` / `#ff5a52` |

Radius is 3 px (buttons 4 px) everywhere except round icon buttons and swatches. Type: Barlow (text, 10.5 pt) and
Barlow Semi Condensed for titles, tabs, labels and numbers, uppercase with wide tracking. Bundled
under `gtune/fonts/` (SIL OFL, see `OFL.txt`).

## Structure

- **Home**: one tile per device (picture in a pool of light, name, one status line: profile in use,
  battery). The mouse tile glows in the active profile's lighting colours.
- **Top bar**: back arrow and device name on the left; the device's own controls in the middle (mouse:
  profile picker, Use now, profile options; headset: battery); a note on the right. Alt+Left and the
  mouse's Back button return home.
- **Rail**: 64 px, icons only (caption as tooltip), accent bar and tint for the current section.
- **Panel**: 360 px on the left; section title, then that section's controls. Categories and zones
  are underlined text tabs; commands and presets are flat rows with an accent bar when chosen.
- **Stage**: the rest, lit from the middle.
- **Footer** (mouse): save state dot (green saved / amber unsaved), Discard, primary Save to mouse; Ctrl+S.

## Components

- **Device view**: two views of the G502 with a pager under it (`g502.VIEWS`; Page Up / Page Down):
  straight from above, which is the default, and from the left side. Between them they show every
  programmable button in its real place: from above the two main buttons and the wheel with its
  tilt, G7/G8 on the edge of the left button, G9 behind the wheel and forward and back on the thumb
  side; from the side the seven buttons that can be seen there, the sniper button among them, with
  the labels above and below the mouse. Selecting a button the current view does not show flips to
  the view that does. Moulded panels with their own light and shade, a ribbed metal wheel, rubber
  grip texture, grain, a cast shadow. The body is rendered once per size and cached; the lit zones
  and the selected button are drawn on top. Each button has a callout: dot, elbow leader, label
  tile, de-overlapped on both sides. The selected button glows accent on the mouse and its tile;
  arrow keys walk every button. The DPI window and the mark on the palm glow in the profile's
  colours on every page.
- **Generic devices** (`generic_art.py`): a plain mouse from above, a keyboard and a small unit, in the
  same light and grain, with a lit ring where a logo would be so no brand is drawn. A mouse GTune
  has no drawing of gets its callouts on the plain mouse, each button placed by what it does out of
  the box. The generic page is one settings panel grouped Pointer, Scrolling, Buttons and keys,
  Keyboard, Lighting, Sound, Device, with the device, its battery and firmware on the stage and a
  line saying the model is untested. With more than three devices the home tiles narrow, then scroll.
- **Headset view**: the left ear cup from the side with the band, fork, spun-metal disc, mute,
  volume wheel, power switch, charging port and microphone. The power lamp is lit when the headset
  answers; on the cable a plug sits in the port and light runs up it.
- **Charge readout**: large level, state and time to full; a ten-cell battery bar with a moving
  sheen and a pulsing next cell while charging; live voltage, charging rate (or time left) and
  what the headset itself reports; the level over the last 6 hours (cyan on the cable, grey on
  battery, dotted where GTune was not running).
- **Buttons**: a short vertical gradient with a lit top edge, 4 px radius, Barlow Semi Condensed
  semibold; primary in the accent with the same build.
- **Profile picker**: the profile name as a button with a menu.
- **Macros**: a sixth tab in Assignments lists the mouse's macros like any other action (click to
  assign) with Edit beside each and "Record a new macro…" under them. The recorder is a dialog:
  name, one wide record button that takes every key while it is on (Esc and Tab included), the
  steps as a list with waits indented, add/remove under it, the repeat mode as a segmented row, and
  a line that says how much of the slot is used. Nothing reaches the mouse until Save to mouse.
- **DPI track**: log scale 100–25 600, numbered markers, white ring = default, amber = sniper;
  drag or arrow keys (Shift = ×10 step).
- **EQ graph**: curve with gradient fill and one draggable node per band, 0.5 dB steps on the PC
  and whole dB in the headset,
  double-click resets, keyboard ← → ↑ ↓.
- **Switches**: rendered PNG track+knob at startup (`~/.cache/gtune/`) because Qt stylesheets
  can't draw a knob.
- **Level meter**: rounded bar, accent → green → amber → red gradient, white peak hold, amber gate line.
- **Rule rows**: panel-coloured rows with name, muted app id, profile picker and a ghost Remove.

## Screens

`docs/home.png`, `docs/assignments.png`, `docs/macros.png`, `docs/macro-dialog.png`, `docs/assignments-side.png`, `docs/sensitivity.png`, `docs/lighting.png`, `docs/games.png`,
`docs/equalizer.png`, `docs/voice.png`, `docs/headset.png`, `docs/headset-charging.png` (sample data).
