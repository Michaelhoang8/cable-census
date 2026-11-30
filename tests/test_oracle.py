"""Authored malformed-format tests for the independent handoff reader."""

import struct
import unittest

import numpy as np

from scripts.verify_handoff import dxf_entities, geometry, project


def point(x=285000, y=5660000, srs=32612):
    return b"GP\x00\x01" + struct.pack("<i", srs) + struct.pack("<BI2d", 1, 1, x, y)


def drawing(*entities, units=6):
    pairs = [
        (0, "SECTION"),
        (2, "HEADER"),
        (9, "$INSUNITS"),
        (70, units),
        (0, "ENDSEC"),
        (0, "SECTION"),
        (2, "ENTITIES"),
    ]
    for identifier in entities:
        pairs.extend(
            [
                (0, "POINT"),
                (8, "SIGNALS_SOURCE"),
                (10, 285000),
                (20, 5660000),
                (30, 0),
                (1001, "CABLE_CENSUS"),
                (1000, "signal"),
                (1000, identifier),
            ]
        )
    pairs.extend([(0, "ENDSEC"), (0, "EOF")])
    return "".join(f"{key}\n{value}\n" for key, value in pairs).encode()


class IndependentReaderTests(unittest.TestCase):
    def test_projection_central_meridian_and_equator(self):
        result = project([[-111, 0], [-111, 45], [-111, 51], [-112, 0], [-110, 0]])
        np.testing.assert_array_equal(result[:3, 0], [500000, 500000, 500000])
        np.testing.assert_array_equal(result[[0, 3, 4], 1], [0, 0, 0])
        self.assertAlmostEqual(result[3, 0] + result[4, 0], 1000000, places=8)
        self.assertTrue(np.all(np.diff(result[:3, 1]) > 0))

    def test_wkb_point_and_line(self):
        kind, xy = geometry(point())
        self.assertEqual(kind, 1)
        np.testing.assert_array_equal(xy, [[285000, 5660000]])
        raw = (
            b"GP\x00\x01"
            + struct.pack("<i", 32612)
            + struct.pack("<BII4d", 1, 2, 2, 1, 2, 3, 4)
        )
        self.assertEqual(geometry(raw)[0], 2)
        np.testing.assert_array_equal(geometry(raw)[1], [[1, 2], [3, 4]])

    def test_bad_wkb_crs_length_finiteness_and_dimension_rejected(self):
        cases = [
            point(srs=4326),
            point(float("nan")),
            point() + b"x",
            point()[:-1],
            b"XX" + point()[2:],
            point()[:3] + b"\x11" + point()[4:],
            point()[:9] + struct.pack("<I", 1001) + point()[13:],
        ]
        for index, raw in enumerate(cases):
            with self.subTest(index=index), self.assertRaises(ValueError):
                geometry(raw)

    def test_dxf_numeric_id_stays_string(self):
        entities = dxf_entities(drawing("001"))
        self.assertEqual(set(entities), {("SIGNALS_SOURCE", "001")})
        np.testing.assert_array_equal(
            entities["SIGNALS_SOURCE", "001"], [[285000, 5660000]]
        )

    def test_duplicate_dxf_units_and_missing_xdata_rejected(self):
        cases = [
            drawing("1", "1"),
            drawing("1", units=1),
            drawing("1").replace(b"CABLE_CENSUS", b"UNBOUND"),
            drawing("1").replace(b"20\n5660000\n", b""),
            drawing("1") + b"0\n",
        ]
        for index, raw in enumerate(cases):
            with self.subTest(index=index), self.assertRaises(ValueError):
                dxf_entities(raw)


if __name__ == "__main__":
    unittest.main()
