# SPDX-License-Identifier: GPL-3.0-or-later
"""Mock 135i fixtures for the lock tests."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from pyopticfilm.device.model_135i import MODEL_135I
from pyopticfilm.scanner import Scanner
from pyopticfilm.usb.fake import MockFilmLoaderTransport
from pyopticfilm.usb.protocol import REQUEST_BUFFER, VALUE_BUFFER


@dataclass
class Recorder(MockFilmLoaderTransport):
    """Mock 135i that keeps the register file at every START and the AHB uploads."""

    starts: list[dict[int, int]] = field(default_factory=list)
    writes: list[tuple[int, int]] = field(default_factory=list)
    ahb: list[tuple[int, bytes]] = field(default_factory=list)
    _pending: list | None = None

    def _after_register_write(self, addr: int, value: int) -> None:
        self.writes.append((addr, value & 0xFF))
        if addr == 0x0F and value & 0xFF == 0x01:
            self.starts.append(dict(self.registers))
        super()._after_register_write(addr, value)

    def _handle_control(self, txn):  # type: ignore[no-untyped-def]
        if (
            txn.operation == "control_write"
            and txn.request == REQUEST_BUFFER
            and txn.value == VALUE_BUFFER
            and txn.index == 0x01
        ):
            addr = int.from_bytes(txn.data[:4], "little")
            size = int.from_bytes(txn.data[4:8], "little")
            self._pending = [addr, size, bytearray()]
        return super()._handle_control(txn)

    def bulk_write(self, data, *, timeout_ms=None):  # type: ignore[no-untyped-def]
        n = super().bulk_write(data, timeout_ms=timeout_ms)
        if self._pending is not None:
            self._pending[2] += bytes(data)
            if len(self._pending[2]) >= self._pending[1]:
                self.ahb.append((self._pending[0], bytes(self._pending[2])))
                self._pending = None
        return n


def reg(regs: dict[int, int], addr: int, width: int) -> int:
    """Big-endian register value of ``width`` bytes at ``addr``."""
    out = 0
    for i in range(width):
        out = (out << 8) | regs.get(addr + i, 0)
    return out


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _s: None)


@pytest.fixture
def rec() -> Recorder:
    return Recorder()


@pytest.fixture
def scanner(rec, tmp_path):
    sc = Scanner.open_fake(MODEL_135I, rec, calib_cache=tmp_path / "calib.json")
    yield sc
    sc.close()
