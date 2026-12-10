"""
Hardware simulator: wraps any capture device and injects the faults real classroom hardware
produces, so failure handling can be tested without the hardware.

    sim://?disconnect_after=40           camera unplugged after 40 frames
    sim://?fail_open=1                   camera never opens
    sim://?freeze_after=20               sensor stuck: the same frame repeats
    sim://?drop_every=3                  every 3rd read fails once (flaky link), next read succeeds
    sim://?dark=0.2                      frames at 20% brightness (poor lighting)
    sim://?inner=clip.avi&dark=0.5       the same faults on top of a recorded clip
"""

from typing import Optional

import numpy as np

from ai_engine.hardware.interfaces import CaptureDevice, DeviceInfo, ReadResult


class SimulatedFaultDevice(CaptureDevice):
    name = "sim"

    def __init__(
        self,
        inner: CaptureDevice,
        disconnect_after: Optional[int] = None,
        fail_open: bool = False,
        freeze_after: Optional[int] = None,
        drop_every: Optional[int] = None,
        dark: Optional[float] = None,
    ):
        self.inner = inner
        self.disconnect_after = disconnect_after
        self.fail_open = fail_open
        self.freeze_after = freeze_after
        self.drop_every = drop_every
        self.dark = dark
        self._reads = 0
        self._frozen: Optional[np.ndarray] = None
        self._open = False

    def open(self) -> bool:
        if self.fail_open:
            return False
        self._reads = 0
        self._frozen = None
        self._open = self.inner.open()
        return self._open

    def read(self) -> ReadResult:
        if not self._open:
            return False, None
        self._reads += 1
        if self.disconnect_after is not None and self._reads > self.disconnect_after:
            return False, None
        if self.drop_every and self._reads % self.drop_every == 0:
            return False, None
        if self._frozen is not None:
            return True, self._frozen.copy()
        ok, frame = self.inner.read()
        if not ok or frame is None:
            return ok, frame
        if self.dark is not None:
            frame = (frame.astype(np.float32) * float(self.dark)).clip(0, 255).astype(np.uint8)
        if self.freeze_after is not None and self._reads >= self.freeze_after:
            self._frozen = frame.copy()
        return True, frame

    def close(self) -> None:
        self._open = False
        self._frozen = None
        self.inner.close()

    @property
    def is_open(self) -> bool:
        return self._open

    def info(self) -> DeviceInfo:
        i = self.inner.info()
        faults = {k: v for k, v in {
            "disconnect_after": self.disconnect_after, "fail_open": self.fail_open or None,
            "freeze_after": self.freeze_after, "drop_every": self.drop_every, "dark": self.dark,
        }.items() if v is not None}
        return DeviceInfo(driver=self.name, uri=f"sim:{i.uri}", live=i.live, width=i.width, height=i.height, fps=i.fps,
                          extra={"inner": i.driver, "faults": faults})
