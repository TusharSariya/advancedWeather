"""Offline adapter tests using synthetic rows in the read-only #761 index."""

from contextlib import closing
from datetime import datetime, timedelta
from fractions import Fraction
import json
from pathlib import Path
import sqlite3
from struct import pack
from tempfile import TemporaryDirectory
from unittest import TestCase

from m4.wn3.expanded import ALIASES, ExpandedIndex, RIGHTS, SCHEMA

from .v4_cloud_inputs import CLOUD_FIELDS, read_cloud_inputs
from .v4_paths import PathModel


RUN = datetime.fromisoformat("2024-01-01T00:00:00+00:00")
EXPIRES = "2099-01-01T00:00:00+00:00"
SHORT, LONG = "a" * 64, "b" * 64


def lead(hour):
    return (RUN + timedelta(hours=hour)).isoformat()


class CloudInputTests(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())).resolve() / "synthetic.sqlite"
        self.cells = [
            dict(id=1080 * 3600 + x, lat=18, lon=x / 10, alias=alias)
            for x, alias in zip((200, 201), ALIASES, strict=True)
        ]
        self.metadata = dict(
            cells=self.cells, units=dict.fromkeys(CLOUD_FIELDS, "1"), rights=RIGHTS,
            readiness=lead(2), expires=EXPIRES,
        )
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(SCHEMA)
            db.executemany("INSERT INTO snapshots VALUES (?, ?, ?)",
                           ((lead(0), pin, json.dumps(self.metadata)) for pin in (SHORT, LONG)))
            for hour, band, receipt in ((24, "first", 3), (25, "second", 4),
                                        (240, "edge", 5), (241, "next", 6)):
                db.execute("INSERT INTO bands VALUES (?, ?, ?)", (band, lead(receipt), "{}"))
                db.execute("INSERT INTO snapshot_bands VALUES (?, ?)", (LONG, band))
                if hour <= 240:
                    db.execute("INSERT INTO snapshot_bands VALUES (?, ?)", (SHORT, band))
                for field, value in zip(CLOUD_FIELDS, (0.25, 0.125, 0.125, 0.375), strict=True):
                    pair_values = [value] * 128
                    if hour == 25 and field == CLOUD_FIELDS[1]:
                        pair_values[127] = float("nan")
                    if hour == 24 and field == CLOUD_FIELDS[3]:
                        pair_values[126] = 0.125
                    db.execute("INSERT INTO samples VALUES (?, ?, ?, ?)",
                               (band, hour, field, pack("<128f", *pair_values)))
        self.path.chmod(0o600)

    def read(self, **overrides):
        args = dict(
            run=lead(0), revision=LONG, cutoff=lead(6),
            cell_ids=[cell["id"] for cell in self.cells],
            start=lead(24), end=lead(25),
            member_masses={0: Fraction(1, 4), 63: Fraction(1, 64)}, assume_cell_union=True,
        )
        with ExpandedIndex(self.path) as index:
            return read_cloud_inputs(index, **(args | overrides))

    def test_provider_values_and_default_abstention(self):
        result = self.read(assume_cell_union=False)
        self.assertEqual(result.counts(), dict(eligible=0, impossible=1, missing=1, unsupported=6))
        self.assertEqual(result.members[1].footprints[0].frames[0].fractions, (0.25, 0.125, 0.125, 0.125))
        self.assertEqual(result.members[1].footprints[1].frames[1].fractions, (0.25, None, 0.125, 0.375))
        self.assertEqual(result.frames[-1].field_gaps, (None, "native_mask", None, None))
        site = result.sites[0]
        draws = result.paths(PathModel("stationary"), seed=3, replicates=1)
        self.assertIsNone(draws[0].mask_at(site.name, lead(24), site.center_km))

    def test_conditional_draws_share_motion_and_retain_missing_mass(self):
        result = self.read()
        self.assertEqual(result.counts(), dict(eligible=6, impossible=1, missing=1, unsupported=0))
        home, away = result.sites
        self.assertEqual(home.bounds_km[2], away.bounds_km[0])
        east_speed = (away.center_km[0] - home.center_km[0]) / 3600
        model = PathModel("advected", velocity_km_s=(east_speed, 0))
        draws = result.paths(model, seed=3, replicates=7)
        rerun = self.read(member_masses={63: Fraction(1, 64), 0: Fraction(1, 4)})
        repeated = rerun.paths(model, seed=3, replicates=7)
        self.assertEqual(sum(draw.mass for draw in draws[:7]), Fraction(1, 4))
        self.assertEqual(sum(draw.mass for draw in draws[7:]), Fraction(1, 64))
        for draw, again in zip(draws[:7], repeated[7:], strict=True):
            mask = draw.mask_at(home.name, lead(24), home.center_km)
            self.assertIn(mask, range(8))
            self.assertEqual(mask, draw.mask_at(away.name, lead(25), away.center_km))
            self.assertEqual(mask, again.mask_at(home.name, lead(24), home.center_km))
        for draw in draws[7:]:
            self.assertIsNone(draw.mask_at(home.name, lead(24), home.center_km))
            self.assertIsNone(draw.mask_at(away.name, lead(25), away.center_km))

    def test_cutoff_and_pinned_short_revision_do_not_fall_back(self):
        early = self.read(cutoff=lead(3), member_masses={0: 1})
        self.assertEqual(early.counts()["eligible"], 2)
        self.assertEqual(early.counts()["missing"], 2)
        self.assertTrue(all(frame.field_gaps == ("late_parent",) * 4
                            for frame in early.frames[2:]))
        absent = self.read(revision=SHORT, start=lead(240), end=lead(241))
        full = self.read(start=lead(240), end=lead(241))
        self.assertEqual(absent.counts()["missing"], 4)
        self.assertEqual(full.counts()["eligible"], 8)
        self.assertTrue(all(frame.field_gaps == ("band_not_retained",) * 4
                            for frame in absent.frames if frame.valid == lead(241)))
        unknown = self.read(revision="c" * 64)
        self.assertEqual(unknown.counts()["missing"], 8)
        self.assertTrue(all(frame.field_gaps == ("revision_not_indexed",) * 4 for frame in unknown.frames))

    def test_invalid_support_units_and_cadence(self):
        with self.assertRaisesRegex(ValueError, "hourly window"):
            self.read(start=lead(24).replace(":00:00+", ":30:00+"))
        self.metadata["units"][CLOUD_FIELDS[0]] = "%"
        self.set_metadata()
        with self.assertRaisesRegex(ValueError, "dimensionless"):
            self.read()
        self.metadata["units"][CLOUD_FIELDS[0]] = "1"
        self.cells[0]["lon"] += 0.1
        self.set_metadata()
        with self.assertRaisesRegex(ValueError, "centre support"):
            self.read()

    def test_invalid_native_domain_is_rejected(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE samples SET payload=? WHERE lead=? AND field=?",
                       (pack("<128f", *([1.125] * 128)), 24, CLOUD_FIELDS[0]))
        with self.assertRaisesRegex(ValueError, "invalid native cloud fraction"):
            self.read()

    def test_expired_parent_values_remain_unavailable(self):
        self.metadata["expires"] = lead(6)
        self.set_metadata()
        result = self.read()
        self.assertEqual(result.counts()["missing"], 8)
        self.assertTrue(all(frame.field_gaps == ("expired_parent",) * 4 for frame in result.frames))
        with self.assertRaisesRegex(ValueError, "expired"):
            result.paths(PathModel("stationary"), seed=3, replicates=1)

    def set_metadata(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE snapshots SET metadata=?", (json.dumps(self.metadata),))
