"""
Capture-light drivers (PRD FR-006/FR-103: a visible indicator while the camera captures).

    log            log line on each change (default on a laptop)
    none           no indicator
    gpio:<pin>     LED on a GPIO pin via gpiozero (Raspberry Pi), e.g. gpio:17
    sysfs:<path>   write 1/0 to a file, e.g. /sys/class/leds/led0/brightness
"""

import logging

from ai_engine.hardware.interfaces import IndicatorDevice

logger = logging.getLogger("rit_sync_vision.hardware.indicator")


class LogIndicator(IndicatorDevice):
    name = "log"

    def __init__(self):
        self._on = False

    def set(self, on: bool) -> None:
        if on != self._on:
            logger.info("Capture indicator %s", "ON" if on else "OFF")
        self._on = on

    @property
    def is_on(self) -> bool:
        return self._on


class NullIndicator(LogIndicator):
    name = "none"

    def set(self, on: bool) -> None:
        self._on = on


class GpioIndicator(IndicatorDevice):
    name = "gpio"

    def __init__(self, pin: int):
        from gpiozero import LED  # only on the device; import error surfaces at configuration time

        self._led = LED(int(pin))

    def set(self, on: bool) -> None:
        self._led.on() if on else self._led.off()

    @property
    def is_on(self) -> bool:
        return bool(self._led.is_lit)


class SysfsIndicator(IndicatorDevice):
    name = "sysfs"

    def __init__(self, path: str):
        self.path = path
        self._on = False

    def set(self, on: bool) -> None:
        try:
            with open(self.path, "w") as f:
                f.write("1" if on else "0")
            self._on = on
        except OSError as exc:
            logger.error("Capture indicator write failed (%s)", type(exc).__name__)

    @property
    def is_on(self) -> bool:
        return self._on
