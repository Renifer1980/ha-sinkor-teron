"""Light platform for Invital Sinkor Teron."""

from __future__ import annotations

import colorsys
from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_HS_COLOR,
    ATTR_RGB_COLOR,
    ATTR_WHITE,
    ColorMode,
    LightEntity,
)
from homeassistant.const import CONF_HOST, CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import SinkorTeronConfigEntry
from .const import DEFAULT_NAME, DOMAIN
from .protocol import SinkorState


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SinkorTeronConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the light."""
    async_add_entities([SinkorTeronLight(entry)])


def _clamp(v: float) -> int:
    return max(0, min(255, round(v)))


def _is_white(s: SinkorState) -> bool:
    """White mode: W lit and RGB equal, or W dominant and RGB nearly grey."""
    if s.w <= 0:
        return False
    rgb = (s.r, s.g, s.b)
    if s.r == s.g == s.b:
        return True
    return s.w >= max(rgb) and max(rgb) - min(rgb) <= 10


class SinkorTeronLight(CoordinatorEntity, LightEntity):
    """Sinkor Teron light with RGB and White modes."""

    _attr_has_entity_name = False
    _attr_supported_color_modes = {ColorMode.RGB, ColorMode.WHITE}

    def __init__(self, entry: SinkorTeronConfigEntry) -> None:
        super().__init__(entry.runtime_data.coordinator)
        self._client = entry.runtime_data.client
        name = entry.data.get(CONF_NAME) or DEFAULT_NAME
        self._attr_name = name
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=name,
            manufacturer="Invital",
            model="Sinkor Teron (AK001-ZJ21413 / ZG-BK38)",
            configuration_url=f"http://{entry.data[CONF_HOST]}",
        )

    @property
    def _state(self) -> SinkorState:
        return self.coordinator.data

    @property
    def is_on(self) -> bool:
        return self._state.is_on

    @property
    def color_mode(self) -> ColorMode:
        # Always report RGB: mushroom-light-card's colour slider reads
        # attributes.rgb_color and crashes (TypeError on rgb_color[0]) when it is
        # None, which HA does for color_mode "white". White is still exposed via
        # supported_color_modes and the "white" service parameter.
        return ColorMode.RGB

    @property
    def brightness(self) -> int:
        s = self._state
        if _is_white(s):
            return max(s.w, s.r, s.g, s.b)
        return max(s.r, s.g, s.b)

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        s = self._state
        if _is_white(s):
            return (255, 255, 255)
        peak = max(s.r, s.g, s.b)
        if peak > 0:
            return tuple(min(255, round(c * 255 / peak)) for c in (s.r, s.g, s.b))  # type: ignore[return-value]
        return (255, 255, 255)

    async def _apply(self, r: int, g: int, b: int, w: int) -> None:
        if not self._state.is_on:
            await self._client.async_turn_on()
        await self._client.async_set_rgbw(r, g, b, w)
        self.coordinator.async_set_updated_data(SinkorState(True, r, g, b, w))

    async def async_turn_on(self, **kwargs: Any) -> None:
        if ATTR_WHITE in kwargs:
            val = kwargs[ATTR_WHITE]
            if not val or val is True:
                val = 255
            val = _clamp(val)
            await self._apply(val, val, val, val)
            return

        if ATTR_RGB_COLOR in kwargs or ATTR_HS_COLOR in kwargs:
            if ATTR_RGB_COLOR in kwargs:
                r, g, b = kwargs[ATTR_RGB_COLOR]
            else:
                h_, s_ = kwargs[ATTR_HS_COLOR]
                r, g, b = (round(c * 255) for c in colorsys.hsv_to_rgb((h_ % 360) / 360, s_ / 100, 1))
            brightness = kwargs.get(ATTR_BRIGHTNESS, self.brightness or 255)
            if (r, g, b) == (255, 255, 255):
                # Colour wheel centre / white selection -> full white on all channels.
                v = _clamp(brightness)
                await self._apply(v, v, v, v)
                return
            # Any real colour: keep brightness, switch off the W channel.
            if _is_white(self._state) and ATTR_BRIGHTNESS not in kwargs:
                brightness = 255
            scale = brightness / 255.0
            await self._apply(_clamp(r * scale), _clamp(g * scale), _clamp(b * scale), 0)
            return

        if ATTR_BRIGHTNESS in kwargs:
            b = _clamp(kwargs[ATTR_BRIGHTNESS])
            if self.color_mode == ColorMode.WHITE:
                await self._apply(b, b, b, b)
                return
            r0, g0, b0 = self.rgb_color or (255, 255, 255)
            if (r0, g0, b0) == (255, 255, 255):
                await self._apply(b, b, b, b)
                return
            scale = b / 255.0
            await self._apply(_clamp(r0 * scale), _clamp(g0 * scale), _clamp(b0 * scale), 0)
            return

        await self._client.async_turn_on()
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._client.async_turn_off()
        s = self._state
        self.coordinator.async_set_updated_data(SinkorState(False, s.r, s.g, s.b, s.w))

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()
