# SPDX-License-Identifier: GPL-3.0-or-later
"""USBPcap capture parse + Lab decode helpers (no display)."""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np

from pyopticfilm.device.model_7400 import MODEL_7400
from pyopticfilm.device.model_8200i import MODEL_8200I
from pyopticfilm.device.model_8300i_se import MODEL_8300I_SE
from pyopticfilm.usb.protocol import (
    REQUEST_BUFFER,
    REQUEST_TYPE_OUT,
    VALUE_SET_REGISTER,
)
from tools.scanlab.capture_pcap import (
    ME_EXPOSURE_LONG,
    ME_EXPOSURE_SHORT,
    USBPCAP_CONTROL_STAGE_SETUP,
    USBPCAP_INFO_PDO_TO_FDO,
    USBPCAP_TRANSFER_BULK,
    USBPCAP_TRANSFER_CONTROL,
    BufferPreamble,
    CaptureAnalysis,
    UsbPcapPacket,
    _keep_bulk_in_payload,
    analyze_usbpcap,
    build_usbpcap_packet,
    carve_bulk_after_preamble,
    classify_capture_pass_kind,
    classify_capture_pass_label,
    decode_capture_bulk,
    format_capture_usb_log_lines,
    geometry_for_capture_decode,
    is_ir_capture_pass,
    is_me_long_pass,
    motor_register_diff,
    optical_snapshot,
    wrap_pcap_classic,
)


def _reg_write_packets(pairs: list[tuple[int, int]]) -> list[bytes]:
    """USBPcap SETUP with embedded OUT data (real Windows capture layout)."""
    payload = b"".join(bytes((a & 0xFF, v & 0xFF)) for a, v in pairs)
    setup = struct.pack(
        "<BBHHH",
        REQUEST_TYPE_OUT,
        REQUEST_BUFFER,
        VALUE_SET_REGISTER,
        0,
        len(payload),
    )
    return [
        build_usbpcap_packet(
            transfer=USBPCAP_TRANSFER_CONTROL,
            endpoint=0x00,
            info=0,
            data=setup + payload,
            control_stage=USBPCAP_CONTROL_STAGE_SETUP,
        ),
    ]


def _u16_bytes(addr: int, value: int) -> list[tuple[int, int]]:
    return [(addr, (value >> 8) & 0xFF), (addr + 1, value & 0xFF)]


def _u24_bytes(addr: int, value: int) -> list[tuple[int, int]]:
    return [
        (addr, (value >> 16) & 0xFF),
        (addr + 1, (value >> 8) & 0xFF),
        (addr + 2, value & 0xFF),
    ]


def test_analyze_usbpcap_registers_and_bulk(tmp_path: Path):
    # Optical window: DPISET=200 (1200 dpi on the 7400 v2), STR=0 END=16, LINCNT=2, FEEDL=100
    pairs: list[tuple[int, int]] = []
    pairs += _u16_bytes(0x2C, 200)
    pairs += _u16_bytes(0x30, 0)
    pairs += _u16_bytes(0x32, 16)
    pairs += _u24_bytes(0x25, 2)
    pairs += _u24_bytes(0x3D, 100)
    pairs.append((0x04, 0x60))  # 16-bit

    pixels, lines, channels = 16, 2, 3
    # Chunky RGB16: each pixel R,G,B little-endian
    row = []
    for x in range(pixels):
        row.extend([x & 0xFF, 0x00, 0x10, 0x00, 0x20, 0x00])  # R=x, G=0x10, B=0x20
    bulk = bytes(row) * lines
    # Split into USB-sized chunks with small status INs between (real captures
    # use 512-byte status; fixtures stay below the image chunk size).
    chunk = 64
    chunks = [bulk[i : i + chunk] for i in range(0, len(bulk), chunk)]

    packets = _reg_write_packets(pairs)
    for c in chunks:
        packets.append(
            build_usbpcap_packet(
                transfer=USBPCAP_TRANSFER_BULK,
                endpoint=0x81,
                info=USBPCAP_INFO_PDO_TO_FDO,
                data=c,
            )
        )
        packets.append(
            build_usbpcap_packet(
                transfer=USBPCAP_TRANSFER_BULK,
                endpoint=0x81,
                info=USBPCAP_INFO_PDO_TO_FDO,
                data=b"\x00" * 16,
            )
        )
    pcap = tmp_path / "8100_sample.pcap"
    pcap.write_bytes(wrap_pcap_classic(packets))

    analysis = analyze_usbpcap(pcap)
    assert analysis.image_bulk == bulk
    assert len(analysis.bulk_ins) == len(chunks) + len(chunks)  # image + status
    snap = optical_snapshot(analysis.registers, asic="GL845")
    assert snap["dpiset"] == 200
    assert snap["strpixel"] == 0
    assert snap["endpixel"] == 16
    assert snap["lincnt"] == 2
    assert snap["feedl"] == 100

    rgb, geo = decode_capture_bulk(MODEL_7400, analysis, dpi=1200, planar=False)
    assert rgb.shape == (lines, pixels, channels)
    assert int(rgb[0, 5, 0]) == 5  # R
    assert int(rgb[0, 5, 1]) == 0x10
    assert int(rgb[0, 5, 2]) == 0x20
    assert geo.pixels == 16

    # Planar layout of the same bytes looks different
    rgb_p, _ = decode_capture_bulk(MODEL_7400, analysis, dpi=1200, planar=True)
    assert rgb_p.shape == rgb.shape
    assert not np.array_equal(rgb_p, rgb)

    diff = "\n".join(motor_register_diff(MODEL_7400, analysis, dpi=1200))
    assert "Capture DPISET=200" in diff
    assert "Capture LINCNT=2" in diff
    assert "Capture FEEDL=100" in diff

    log = "\n".join(format_capture_usb_log_lines(analysis))
    assert "======== CAPTURE" in log
    assert "control_write" in log
    assert "bulk_read" in log
    assert "register writes" in log


def test_capture_pass_classification():
    assert is_ir_capture_pass({0x03: 0x20, 0x37: 0xc0})
    assert not is_ir_capture_pass({0x03: 0x30, 0x37: 0xc0})
    # 8200i colour pass at 900 dpi: lamp on, and 0x37 happens to have bit 2 set.
    assert not is_ir_capture_pass({0x03: 0x3F, 0x37: 0xA7})
    assert is_ir_capture_pass({0x37: 0x04})
    preview_regs = {0x03: 0x30, 0x2C: 0x00, 0x2D: 0xC8, 0x25: 0, 0x26: 0x12, 0x27: 0xE4}
    assert (
        classify_capture_pass_kind(preview_regs, capture_has_ir=False, asic="GL128")
        == "prescan"
    )
    colour_regs = {0x03: 0x30, 0x2C: 0x01, 0x2D: 0x2C, 0x25: 0, 0x26: 0x19, 0x27: 0xF4}
    assert (
        classify_capture_pass_kind(colour_regs, capture_has_ir=False, asic="GL128")
        == "color"
    )
    assert (
        classify_capture_pass_kind({0x03: 0x20, 0x2C: 300}, capture_has_ir=True)
        == "ir"
    )


def _exposure_regs(exp: int, *, r03: int = 0x30) -> dict[int, int]:
    return {
        0x03: r03,
        0x7D: (exp >> 16) & 0xFF,
        0x7E: (exp >> 8) & 0xFF,
        0x7F: exp & 0xFF,
        0x2C: 0x01,
        0x2D: 0x2C,
    }


def test_me_exposure_pass_labels():
    short = _exposure_regs(ME_EXPOSURE_SHORT)
    long = _exposure_regs(ME_EXPOSURE_LONG)
    ir = _exposure_regs(ME_EXPOSURE_SHORT, r03=0x20)
    assert not is_me_long_pass(short)
    assert is_me_long_pass(long)
    assert not is_me_long_pass(ir)
    assert (
        classify_capture_pass_label(short, kind="color", capture_has_me=True)
        == "color ME-short"
    )
    assert (
        classify_capture_pass_label(long, kind="color", capture_has_me=True)
        == "color ME-long"
    )
    assert (
        classify_capture_pass_label(short, kind="color", capture_has_me=False) == "color"
    )
    assert classify_capture_pass_label(ir, kind="ir", capture_has_me=True) == "ir"


def test_me_exposure_pass_labels_8300i_se():
    """8300i short is 15000; adaptive long (~60000) is any exp above short."""
    short = _exposure_regs(15000)
    long = _exposure_regs(60000)
    se_long = _exposure_regs(ME_EXPOSURE_LONG)
    assert not is_me_long_pass(short, model=MODEL_8300I_SE)
    assert is_me_long_pass(long, model=MODEL_8300I_SE)
    assert is_me_long_pass(se_long, model=MODEL_8300I_SE)
    assert not is_me_long_pass(short)  # no model: SE equality only
    assert not is_me_long_pass(long)  # 60000 ≠ SE 42000 without model
    assert (
        classify_capture_pass_label(
            short, kind="color", capture_has_me=True, model=MODEL_8300I_SE
        )
        == "color ME-short"
    )
    assert (
        classify_capture_pass_label(
            long, kind="color", capture_has_me=True, model=MODEL_8300I_SE
        )
        == "color ME-long"
    )


def test_keep_bulk_in_payload_skips_unaligned_status():
    # 7200: 65508-byte image URB is already RGB16-aligned; 512-byte status is not.
    assert _keep_bulk_in_payload(65508, 0) is True
    assert _keep_bulk_in_payload(512, 0) is False
    # 1800: 30208 leaves a 4-byte remainder; the following 512 completes a pixel.
    assert _keep_bulk_in_payload(30208, 0) is True
    assert (30208 + 512) % 6 == 0
    assert _keep_bulk_in_payload(512, 30208 % 6) is True
    # Below 7200 the short packets are image data wherever they fall in a pixel.
    assert _keep_bulk_in_payload(512, 29184 % 6, native_dpi=False) is True
    assert _keep_bulk_in_payload(0, 0, native_dpi=False) is False


def _gl128_capture(
    payload_sizes: list[int],
    *,
    announced: int,
    dpiset: int,
    strpixel: int,
    endpixel: int,
    lincnt: int,
    stored: int | None = None,
) -> tuple[CaptureAnalysis, BufferPreamble, bytes]:
    """One image pass: a preamble, then bulk INs of the given sizes with counting bytes.

    With ``stored`` the file keeps only that many bytes of each packet.
    """
    regs = {
        0x2C: dpiset >> 8,
        0x2D: dpiset & 0xFF,
        **{0x82 + i: (strpixel >> (16 - 8 * i)) & 0xFF for i in range(3)},
        **{0x85 + i: (endpixel >> (16 - 8 * i)) & 0xFF for i in range(3)},
        **{0x25 + i: (lincnt >> (16 - 8 * i)) & 0xFF for i in range(3)},
    }
    stream = bytes(i % 251 for i in range(sum(payload_sizes)))
    packets = [UsbPcapPacket(USBPCAP_TRANSFER_CONTROL, 0x00, 0, 0, 0, b"")]
    offset = 0
    for size in payload_sizes:
        kept = size if stored is None else min(size, stored)
        packets.append(
            UsbPcapPacket(
                USBPCAP_TRANSFER_BULK,
                0x81,
                USBPCAP_INFO_PDO_TO_FDO,
                0,
                0,
                stream[offset : offset + kept],
                wire_len=size,
            )
        )
        offset += size
    preamble = BufferPreamble(packet_index=0, w_index=8, bulk_addr=0, bulk_size=announced)
    analysis = CaptureAnalysis(path=Path("synthetic.pcapng"), packets=packets, registers=regs)
    analysis.buffer_preambles.append(preamble)
    return analysis, preamble, stream


def test_short_packets_are_image_data_when_the_pass_adds_up():
    """A read comes back as one large packet and one of 512 bytes. Neither size is a
    whole number of pixels, and every byte belongs to the image."""
    width, rows = 100, 64  # 600 bytes a row
    sizes = [2048, 512] * 15
    assert sum(sizes) == width * 6 * rows
    assert (2048 + 512) % 6 != 0
    analysis, preamble, stream = _gl128_capture(
        sizes, announced=sum(sizes), dpiset=300, strpixel=0, endpixel=width * 4, lincnt=rows * 2
    )
    assert carve_bulk_after_preamble(analysis, preamble) == stream


def test_short_packets_stay_status_when_the_pass_does_not_add_up():
    """7200 dpi on the 8200i SE: one whole line per packet, announced by another formula,
    with 512-byte status packets in between."""
    line = 600
    sizes = [line, 512] * 16
    analysis, preamble, stream = _gl128_capture(
        sizes, announced=4 * 16 * line, dpiset=1200, strpixel=0, endpixel=90, lincnt=4 * 16
    )
    carved = carve_bulk_after_preamble(analysis, preamble)
    assert carved == b"".join(stream[i * (line + 512) : i * (line + 512) + line] for i in range(16))


def test_width_comes_from_the_pixel_span_when_lincnt_counts_rows():
    """On the 8300i SE LINCNT is the number of rows on the wire. A width worked out
    from the buffer size and LINCNT came out doubled, with half the rows."""
    width, rows = 100, 64
    sizes = [width * 6 * rows]
    analysis, preamble, stream = _gl128_capture(
        sizes, announced=sizes[0], dpiset=300, strpixel=40, endpixel=40 + width * 4, lincnt=rows
    )
    geo = geometry_for_capture_decode(MODEL_8300I_SE, analysis, preamble=preamble, bulk=stream)
    assert (geo.pixels, geo.lines, geo.line_bytes) == (width, rows, width * 6)


def test_gl845_capture_is_whole_rgb16_lines_of_the_pixel_window():
    """On the 8200i and 8100 the image is whole lines of the pixel window's width, two
    to an output line, as on the GL128 models."""
    width, rows = 100, 64
    sizes = [2048, 512] * 15
    analysis, preamble, stream = _gl128_capture(
        sizes, announced=sum(sizes), dpiset=300, strpixel=198, endpixel=198 + width * 4, lincnt=rows * 2
    )
    geo = geometry_for_capture_decode(MODEL_8200I, analysis, preamble=preamble, bulk=stream)
    assert (geo.pixels, geo.line_bytes, geo.optical_line_count, geo.lines) == (width, width * 6, rows, rows // 2)


def test_capture_at_a_resolution_the_model_does_not_list_still_decodes():
    """The vendor software scans the 8200i at 1200 dpi, which is not in its table."""
    assert 1200 not in MODEL_8200I.resolutions_dpi
    width, rows = 100, 60
    analysis, preamble, stream = _gl128_capture(
        [width * 6 * rows], announced=width * 6 * rows, dpiset=200, strpixel=198, endpixel=198 + width * 6, lincnt=rows * 2
    )
    geo = geometry_for_capture_decode(MODEL_8200I, analysis, preamble=preamble, bulk=stream)
    assert (geo.resolution, geo.pixels, geo.optical_line_count, geo.lines) == (1200, width, rows, rows // 2)


def test_capture_that_cut_its_packets_gives_the_first_row_of_each_line():
    """7200 dpi: a read is longer than the capture stores. The first of the two rows
    of an output line is whole in the file, starting in the short packet before."""
    line_bytes, lines = 768, 6
    sizes = [512, 1024] * lines
    assert sum(sizes) == 2 * line_bytes * lines
    analysis, preamble, stream = _gl128_capture(
        sizes,
        announced=sum(sizes),
        dpiset=1200,
        strpixel=40,
        endpixel=40 + line_bytes // 6,
        lincnt=4 * lines,
        stored=800,
    )
    carved = carve_bulk_after_preamble(analysis, preamble)
    assert carved == b"".join(stream[i * 2 * line_bytes :][:line_bytes] for i in range(lines))
    geo = geometry_for_capture_decode(MODEL_8200I, analysis, preamble=preamble, bulk=carved)
    assert (geo.pixels, geo.optical_line_count, geo.lines) == (line_bytes // 6, lines, lines)
