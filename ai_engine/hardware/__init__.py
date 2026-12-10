"""
RIT-Sync Vision Hardware Abstraction Layer (HAL).

    from ai_engine.hardware import open_device, open_indicator, register_driver
"""

from ai_engine.hardware.interfaces import CaptureDevice, DeviceInfo, IndicatorDevice
from ai_engine.hardware.registry import (
    UnknownDeviceError,
    available_drivers,
    open_device,
    open_indicator,
    register_driver,
)

__all__ = [
    "CaptureDevice",
    "DeviceInfo",
    "IndicatorDevice",
    "UnknownDeviceError",
    "available_drivers",
    "open_device",
    "open_indicator",
    "register_driver",
]
