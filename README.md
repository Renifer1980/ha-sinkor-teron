# Invital Sinkor Teron (Home Assistant)

Local, dependency-free custom integration for the Invital Sinkor Teron lamp (Zengge/Surplife controller
`AK001-ZJ21413` / `ZG-BK38`, model `0x82`) that the built-in Magic Home (`flux_led`) integration cannot dim or colour.

- Protocol: TCP 5577, state query `81 8a 8b 96`, power `71 23/24 0f a3/a4`.
- Colour/brightness: 25-byte wrapped `b1` frame for the W channel + 9-byte `31 R G B 00 00 f0 0f cs` for RGB.
- Entity: one `light` with colour modes `rgb` + `white`, polled every 15 s.
  - `white: <0-255>` sets all four channels (R=G=B=W) -> white mode with a dedicated brightness slider.
  - `rgb_color: [255, 255, 255]` (e.g. centre of a colour wheel) is treated as full white.
  - Any other `rgb_color` sets pure RGB with W = 0.
  - Brightness-only changes keep the current mode.
  - The state is reported as `white` when W > 0 and RGB is equal/nearly grey, otherwise as `rgb`.

## Install
In HACS, search for **Invital Sinkor Teron** and install it, then restart Home Assistant and go to Settings → Devices & services → Add integration → *Invital Sinkor Teron*.

Alternatively, copy `custom_components/sinkor_teron` to `/config/custom_components/`, restart Home Assistant, then add the integration the same way.














