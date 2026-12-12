# SPDX-License-Identifier: GPL-3.0-or-later
"""OpticFilm 8200i motor and image-memory tables measured from SilverFast USB captures."""

from __future__ import annotations

#: Fast-feed and return-home slope table (ASIC slots 3 and 4), as SilverFast
#: writes it: 256 words, 64102 down to 625. The SANE-derived profile reaches
#: 400 in 100 steps, which is faster than SilverFast ever drives this carriage.
FAST_SLOPE_TABLE_8200I: tuple[int, ...] = (
    64102, 6297, 4716, 3980, 3531, 3217, 2983, 2796, 2645, 2520, 2410, 2316,
    2234, 2160, 2095, 2035, 1982, 1931, 1886, 1845, 1806, 1769, 1734, 1704,
    1673, 1645, 1619, 1593, 1569, 1547, 1525, 1504, 1484, 1465, 1447, 1430,
    1413, 1397, 1381, 1366, 1352, 1339, 1325, 1312, 1300, 1287, 1276, 1264,
    1253, 1243, 1232, 1222, 1212, 1203, 1193, 1184, 1175, 1167, 1158, 1150,
    1142, 1134, 1126, 1119, 1112, 1104, 1097, 1091, 1084, 1077, 1071, 1065,
    1058, 1052, 1046, 1040, 1035, 1029, 1024, 1018, 1013, 1008, 1002, 998,
    992, 988, 983, 978, 973, 969, 964, 960, 956, 951, 947, 943,
    939, 935, 931, 927, 923, 919, 915, 912, 908, 904, 901, 897,
    894, 890, 887, 884, 880, 877, 874, 871, 868, 864, 861, 858,
    855, 852, 849, 846, 844, 841, 838, 835, 833, 830, 827, 825,
    822, 819, 817, 814, 812, 809, 807, 804, 802, 800, 797, 795,
    793, 790, 788, 786, 784, 781, 779, 777, 775, 773, 771, 769,
    767, 764, 763, 761, 759, 757, 755, 753, 751, 749, 747, 745,
    743, 742, 740, 738, 736, 734, 732, 731, 729, 727, 726, 724,
    722, 721, 719, 717, 716, 714, 712, 711, 709, 708, 706, 705,
    703, 702, 700, 699, 697, 695, 694, 693, 691, 690, 688, 687,
    686, 684, 683, 681, 680, 679, 677, 676, 675, 673, 672, 671,
    669, 668, 667, 665, 664, 663, 662, 661, 659, 658, 657, 656,
    654, 653, 652, 651, 650, 649, 647, 646, 645, 644, 643, 642,
    641, 640, 638, 637, 636, 635, 634, 633, 632, 631, 630, 629,
    628, 627, 626, 625,
)

#: Motor registers SilverFast holds for every feed and image pass:
#: ``0x5F`` FMOVDEC (fast-move deceleration steps), ``0x67``/``0x68`` motor
#: PWM, ``0x6A`` FMOVNO (fast-move acceleration steps).
MOTOR_REG_OVERRIDES_8200I: tuple[tuple[int, int], ...] = (
    (0x5F, 0x01),
    (0x67, 0x80),
    (0x68, 0x80),
    (0x6A, 0xFF),
)

#: Scan-slot table (ASIC slots 0-2) SilverFast has loaded during a fast feed:
#: one start word, then the line period.
FEED_START_TABLE_8200I: tuple[int, ...] = (25252,) + (14000,) * 255

#: Step counts that go with :data:`FEED_START_TABLE_8200I` during a fast feed:
#: ``0x21`` STEPNO, ``0x22`` FWDSTEP, ``0x23`` BWDSTEP, ``0x24`` FASTNO, ``0x69`` FSHDEC.
FEED_REGS_8200I: tuple[tuple[int, int], ...] = (
    (0x21, 0x02),
    (0x22, 0x01),
    (0x23, 0x01),
    (0x24, 0x02),
    (0x69, 0x01),
)

#: Buffer layout registers SilverFast writes on the 8200i (``03_prescan``
#: capture), for the larger image memory it selects with ``0x0B = 0x4C``.
#: The SANE layout this model had ends at ``0x0F`` (``0xF6``) where this one
#: ends at ``0x3F``.
MEMORY_LAYOUT_REGS_8200I: dict[int, int] = {
    0x81: 0x6D, 0x82: 0x00, 0x83: 0x00, 0x84: 0x00, 0x85: 0x00, 0x86: 0x00,
    0xD0: 0x0A, 0xD1: 0x0A, 0xD2: 0x0A, 0xE0: 0x00, 0xE1: 0x68, 0xE2: 0x0B,
    0xE3: 0x00, 0xE4: 0x0B, 0xE5: 0x01, 0xE6: 0x15, 0xE7: 0x99, 0xE8: 0x15,
    0xE9: 0x9A, 0xEA: 0x20, 0xEB: 0x32, 0xEC: 0x20, 0xED: 0x33, 0xEE: 0x2A,
    0xEF: 0xCB, 0xF0: 0x2A, 0xF1: 0xCC, 0xF2: 0x35, 0xF3: 0x64, 0xF4: 0x35,
    0xF5: 0x65, 0xF6: 0x3F, 0xF7: 0xFD,
}  # fmt: skip

#: Line select (``0x1E`` low nibble) of SilverFast's image pass on the 8200i
#: (``06_ppi_ladder`` and ``04_color_7200`` captures). One line is output every
#: ``n + 1`` exposure periods and the carriage moves that much slower, so the
#: data rate stays below what USB carries.
LINE_SELECT_8200I: dict[int, int] = {
    900: 0,  # measured
    1800: 0,  # measured
    3600: 1,  # measured
    7200: 2,  # measured
}
