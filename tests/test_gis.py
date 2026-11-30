"""Real source/native GIS and authored failure/concurrency fixtures."""

from contextlib import closing, contextmanager
import http.client
from pathlib import Path
import shutil
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import uuid

import ezdxf
import numpy as np
import pyogrio
from pyogrio import raw

from census.geometry import Geometry
from census.handoff import build
from census.method import identity
from census.server import Handler, Server
from census.service import Service, verify
from census.source import Source, canonical, coordinate, decode, validate_record
from census.store import Conflict, Store


class GisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = Geometry(Source())
        cls.identifier = next(iter(cls.world.signals))
        cls.temporary = tempfile.TemporaryDirectory()
        cls.reference = Path(cls.temporary.name) / "reference"
        cls.receipt = {
            "schema": 1,
            "snapshot": cls.world.source.snapshot,
            "revision": 0,
            "decisions": {},
            "implementation": identity(),
        }
        cls.manifest = build(cls.reference, cls.world, cls.receipt)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def envelope(self, revision=0):
        return {
            "request_id": uuid.uuid4().hex,
            "expected_revision": revision,
            "snapshot": self.world.source.snapshot,
        }

    def decision(self, revision=0):
        return {
            **self.envelope(revision),
            "asset_id": self.identifier,
            "status": "needs_check",
            "note": "Authored test review; publisher remains unchanged",
            "proposed": None,
        }

    def test_frozen_source_complete_and_engine_versions(self):
        self.assertEqual(self.world.summary["signals"], 1822)
        self.assertEqual(self.world.summary["road_segments"], 19416)
        self.assertEqual(self.world.summary["road_vertices"], 177602)
        self.assertEqual(self.world.summary["exact_endpoint_components"], 10)
        self.assertFalse(self.world.summary["projection"]["network_enabled"])
        self.assertEqual(
            self.manifest["tools"]["GDAL"], pyogrio.__gdal_version_string__
        )

    def test_raw_coordinate_and_record_contract_mutations(self):
        for value in (
            [51, -114],
            [-114, float("nan")],
            [True, 51],
            [-114, 51, 2],
            None,
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                coordinate(value)
        source = self.world.signals[self.identifier]
        for change in (
            {"unitid": 123},
            {"longitude": "0"},
            {"point": {"type": "MultiPoint", "coordinates": [[-114, 51]]}},
            {"firstroad": "unsafe\nfield"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_record("signals", {**source, **change})
        for text in ('{"id":1,"id":2}', '{"v":NaN}'):
            with self.assertRaises(ValueError):
                decode(text)

    def test_snapshot_integrity_before_projection(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary) / "source"
            shutil.copytree(self.world.source.directory, directory)
            path = directory / "signals/000000.json.gz"
            path.write_bytes(path.read_bytes() + b"changed")
            with self.assertRaisesRegex(ValueError, "integrity"):
                Source(directory)

    def test_nearest_segments_against_independent_vector_projection(self):
        # Direct vector arithmetic over every source segment; no GEOS nearest/project call.
        starts, ends, owners = [], [], []
        for index, line in enumerate(self.world.roads):
            values = np.asarray(line.coords)
            starts.extend(values[:-1])
            ends.extend(values[1:])
            owners.extend([index] * (len(values) - 1))
        starts, ends, owners = np.asarray(starts), np.asarray(ends), np.asarray(owners)
        vector = ends - starts
        denominator = np.sum(vector * vector, axis=1)
        for identifier in list(self.world.signals)[::73]:
            point = np.asarray(self.world.quality[identifier]["source_xy"])
            along = np.divide(
                np.sum((point - starts) * vector, axis=1),
                denominator,
                out=np.zeros_like(denominator),
                where=denominator != 0,
            )
            nearest = starts + np.clip(along, 0, 1)[:, None] * vector
            distance = np.sqrt(np.sum((nearest - point) ** 2, axis=1))
            road_distance = np.full(len(self.world.roads), np.inf)
            np.minimum.at(road_distance, owners, distance)
            order = sorted(
                range(len(road_distance)),
                key=lambda i: (road_distance[i], int(self.world.road_ids[i])),
            )
            actual = self.world.quality[identifier]
            self.assertAlmostEqual(
                actual["nearest_distance_m"], road_distance[order[0]], delta=2e-9
            )
            self.assertEqual(
                actual["candidates"][0]["id"], self.world.road_ids[order[0]]
            )

    def test_proposal_bounds_and_source_immutability(self):
        point = self.world.quality[self.identifier]["source_xy"]
        original = canonical(self.world.signals[self.identifier])
        result = self.world.inspect(self.identifier, [point[0] + 5, point[1]])
        self.assertEqual(result["movement_m"], 5)
        self.assertEqual(canonical(self.world.signals[self.identifier]), original)
        for value in (
            [point[0] + 101, point[1]],
            [None, 1],
            [float("inf"), point[1]],
            [False, point[1]],
            [point[0]],
            "xy",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.world.inspect(self.identifier, value)

    def test_native_gpkg_numeric_schema_and_exact_round_trip(self):
        package = self.reference / "handoff.gpkg"
        with closing(sqlite3.connect(package)) as connection:
            columns = {
                row[1]: row[2]
                for row in connection.execute("PRAGMA table_info(signals_source)")
            }
            self.assertEqual(columns["asset_id"], "TEXT")
            self.assertEqual(columns["source_longitude"], "REAL")
            self.assertEqual(columns["source_latitude"], "REAL")
            nodes = {
                row[1]: row[2]
                for row in connection.execute("PRAGMA table_info(road_nodes)")
            }
            for field in ("degree", "component", "near_gap_count"):
                self.assertEqual(nodes[field], "INTEGER")
        metadata, _, geometries, fields = raw.read(package, layer="signals_source")
        self.assertEqual(metadata["crs"], "EPSG:32612")
        by_name = dict(zip(metadata["fields"], fields))
        for index, identifier in enumerate(by_name["asset_id"]):
            self.assertEqual(geometries[index], self.world.points[identifier].wkb)
            self.assertEqual(
                by_name["source_longitude"][index],
                float(self.world.signals[identifier]["longitude"]),
            )
        _, _, review_geometries, _ = raw.read(package, layer="signals_review")
        self.assertEqual(list(geometries), list(review_geometries))
        self.assertEqual(len(raw.read(package, layer="review_moves")[2]), 0)

    def test_native_dxf_ids_units_and_all_geometry(self):
        drawing = ezdxf.readfile(self.reference / "handoff.dxf")
        self.assertEqual(drawing.units, 6)
        road_count = signal_count = 0
        for entity in drawing.modelspace():
            tags = entity.get_xdata("CABLE_CENSUS")
            identifier = tags[1].value
            if entity.dxf.layer == "ROADS":
                expected = np.asarray(
                    self.world.roads[self.world.road_index[identifier]].coords
                )
                actual = np.asarray(list(entity.get_points("xy")))
                np.testing.assert_array_equal(actual, expected)
                road_count += 1
            elif entity.dxf.layer == "SIGNALS_SOURCE":
                self.assertEqual(
                    tuple(entity.dxf.location)[:2],
                    tuple(self.world.points[identifier].coords[0]),
                )
                signal_count += 1
        self.assertEqual((road_count, signal_count), (19416, 1822))
        # A second real reader (GDAL DXF driver) sees the same entity population.
        info = pyogrio.read_info(
            self.reference / "handoff.dxf", force_feature_count=True
        )
        self.assertEqual(info["features"], 19416 + 2 * 1822)

    def test_expected_package_inventory_and_byte_tampering(self):
        manifest, files = verify(self.reference, self.receipt)
        self.assertEqual(len(files), 8)
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary) / "package"
            shutil.copytree(self.reference, directory)
            (directory / "crs.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "bytes changed"):
                verify(directory, self.receipt)
            (directory / "manifest.json").write_text('{"files":null}', encoding="utf-8")
            with self.assertRaises(ValueError):
                verify(directory, self.receipt)

    def test_review_conflict_idempotence_and_process_lock(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = Store(temporary, self.world)
            try:
                request = self.decision()
                first = store.save(request)
                self.assertEqual(first, store.save(request))
                self.assertEqual(store.state()["revision"], 1)
                with self.assertRaises(Conflict):
                    store.save({**request, "note": "changed"})
                with self.assertRaises(Conflict):
                    store.save(self.decision())
                with self.assertRaisesRegex(ValueError, "Another service"):
                    Store(temporary, self.world)
            finally:
                store.close()

    def test_read_transaction_prevents_mixed_revision_and_decisions(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = Store(temporary, self.world)
            original = store.connection
            injected = False

            @contextmanager
            def interleaved():
                with original() as db:

                    def trace(sql):
                        nonlocal injected
                        if sql.startswith("SELECT * FROM decisions") and not injected:
                            injected = True
                            store.save(self.decision())

                    db.set_trace_callback(trace)
                    yield db

            try:
                with patch.object(store, "connection", interleaved):
                    observed = store.state()
                self.assertTrue(injected)
                self.assertEqual(observed["revision"], 0)
                self.assertEqual(observed["decisions"], {})
                self.assertEqual(store.state()["revision"], 1)
            finally:
                store.close()

    def test_publication_admission_is_immutable_across_later_reviews(self):
        with tempfile.TemporaryDirectory() as temporary:
            service = Service(temporary, self.world, start=False)
            try:
                request = self.envelope()
                result = service.publish(request)
                self.assertEqual(service.publish(request), result)
                service.save(self.decision())
                receipt = service.store.publication(result["publication_id"])["receipt"]
                self.assertEqual(receipt["revision"], 0)
                self.assertEqual(receipt["decisions"], {})
                service.cancel(result["publication_id"])
                service.execute(result["publication_id"])
                self.assertEqual(
                    service.store.publication(result["publication_id"])["state"],
                    "interrupted",
                )
                self.assertEqual(service.store.state()["revision"], 1)
            finally:
                service.close()

    def test_restart_after_atomic_rename_reconciles_completion(self):
        with tempfile.TemporaryDirectory() as temporary:
            service = Service(temporary, self.world, start=False)
            result = service.publish(self.envelope())
            identifier = result["publication_id"]
            # Controlled crash-window fixture: complete bytes published, SQLite still running.
            service.store.transition(identifier, "running", "Authored restart boundary")
            shutil.copytree(self.reference, service.accepted / identifier)
            service.close()
            recovered = Service(temporary, self.world, start=False)
            try:
                self.assertEqual(
                    recovered.store.publication(identifier)["state"], "completed"
                )
                self.assertGreater(len(recovered.archive(identifier)), 1_000_000)
            finally:
                recovered.close()

    def test_loaded_implementation_drift_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            service = Service(temporary, self.world, start=False)
            try:
                with patch(
                    "census.service.identity", return_value={"sha256": "changed"}
                ):
                    with self.assertRaisesRegex(ValueError, "restart"):
                        service.save(self.decision())
                self.assertEqual(service.store.state()["revision"], 0)
            finally:
                service.close()

    def test_failed_directory_initialization_releases_owner(self):
        for name in ("accepted", "staging"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temporary:
                (Path(temporary) / name).write_bytes(b"Authored blocking file")
                with self.assertRaises(FileExistsError):
                    Service(temporary, self.world, start=False)
                store = Store(temporary, self.world)
                store.close()

    def test_real_http_headers_static_legacy_and_review_conflicts(self):
        with tempfile.TemporaryDirectory() as temporary:
            service = Service(temporary, self.world, start=False)
            server = Server(("127.0.0.1", 0), service)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()

            def request(path, method="GET", body=None, headers=None):
                connection = http.client.HTTPConnection(
                    "127.0.0.1", server.server_port, timeout=5
                )
                try:
                    connection.request(method, path, body, headers or {})
                    response = connection.getresponse()
                    return response.status, dict(response.getheaders()), response.read()
                finally:
                    connection.close()

            try:
                with patch.object(Handler, "header_deadline_seconds", 0.25):
                    for drip in (False, True):
                        with socket.create_connection(
                            ("127.0.0.1", server.server_port), timeout=2
                        ) as stalled:
                            stalled.sendall(b"GET / HTTP/1.1\r\nX-Partial: ")
                            if drip:
                                for _ in range(8):
                                    time.sleep(0.05)
                                    try:
                                        stalled.sendall(b"a")
                                    except OSError:
                                        break
                            else:
                                time.sleep(0.35)
                            try:
                                self.assertEqual(stalled.recv(1024), b"")
                            except ConnectionError:
                                pass  # Windows reports a reset instead of EOF after shutdown.
                for path in (
                    "/",
                    "/app.js",
                    "/style.css",
                    "/legacy/",
                    "/legacy/style.css",
                ):
                    status, headers, content = request(path)
                    self.assertEqual(status, 200)
                    status, head, head_content = request(path, "HEAD")
                    self.assertEqual(status, 200)
                    self.assertEqual(head_content, b"")
                    self.assertEqual(int(head["Content-Length"]), len(content))
                self.assertEqual(request("/legacy")[0], 302)
                self.assertEqual(request("/requirements.txt")[0], 404)
                self.assertEqual(
                    request("/api/state", headers={"Host": "example.com"})[0], 400
                )
                headers = {"Content-Type": "application/json"}
                body = canonical(self.decision())
                self.assertEqual(
                    request("/api/decision", "POST", body, headers)[0], 200
                )
                self.assertEqual(
                    request(
                        "/api/decision", "POST", canonical(self.decision()), headers
                    )[0],
                    409,
                )
                self.assertEqual(
                    request(
                        "/api/decision",
                        "POST",
                        body,
                        {**headers, "Origin": "https://example.com"},
                    )[0],
                    400,
                )
                self.assertEqual(
                    request(
                        "/api/inspect",
                        "POST",
                        b'{"asset_id":null,"proposed":null}',
                        headers,
                    )[0],
                    400,
                )
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
                service.close()


if __name__ == "__main__":
    unittest.main()
