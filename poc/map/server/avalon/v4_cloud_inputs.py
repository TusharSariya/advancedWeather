"""Private adapter from an exact ExpandedIndex pin to conditional regional paths."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from math import cos, isclose, radians

from m4.wn3.expanded import ALIASES, DIGEST, WIDTH
from m4.wn3.trajectories import MEMBERS

from .timeline_index import stamp
from .v4_overlap import _number
from .v4_paths import CloudFrame, Footprint, PinnedMember, build_paths


CLOUD_FIELDS = (
    "low_cloud_cover", "medium_cloud_cover", "high_cloud_cover", "total_cloud_cover",
)
HOUR = timedelta(hours=1)


@dataclass(frozen=True, repr=False)
class CloudSite:
    name: str
    center_km: tuple[Fraction, Fraction]
    bounds_km: tuple[Fraction, Fraction, Fraction, Fraction]


@dataclass(frozen=True, repr=False)
class FrameStatus:
    member: int
    site: str
    valid: str
    status: str
    field_gaps: tuple[str | None, ...]


@dataclass(frozen=True, repr=False)
class CloudInputs:
    """Keep this batch and any derived paths private until the source expiry."""

    members: tuple[PinnedMember, ...]
    sites: tuple[CloudSite, ...]
    frames: tuple[FrameStatus, ...]
    cutoff: str
    release: str | None
    readiness: str | None
    receipt: str | None
    expires: str | None

    def counts(self):
        """Count selected member × valid hour × site frames."""
        counts = dict.fromkeys(("eligible", "impossible", "missing", "unsupported"), 0)
        counts.update(Counter(frame.status for frame in self.frames))
        return counts

    def paths(self, model, *, seed, replicates):
        """Subdivide the original member masses in one paired regional draw set."""
        if self.expires is not None and stamp(self.expires) <= datetime.now(timezone.utc):
            raise ValueError("cloud input retention expired")
        return build_paths(self.members, model, seed=seed, replicates=replicates)


def _sites(cells, cell_ids):
    """Project the nominal 0.1-degree grid into one local plane for the experiment."""
    indices = []
    if tuple(cell["id"] for cell in cells) != cell_ids:
        raise ValueError("cloud cell order differs from the pin")
    for alias, cell in zip(ALIASES, cells, strict=True):
        lat, lon = cell["lat"], cell["lon"]
        if lat is None and lon is None:
            continue
        y, x = divmod(cell["id"], WIDTH)
        if (cell.get("alias") != alias or type(lat) not in (float, int)
                or type(lon) not in (float, int) or abs(lat) >= 89.95
                or not isclose(lat, y / 10 - 90, rel_tol=0, abs_tol=1e-5)
                or not isclose(lon, x / 10, rel_tol=0, abs_tol=2e-5)):
            raise ValueError("invalid native town centre support")
        indices.append((alias, x, y))
    if not indices:
        return ()
    _, x0, y0 = indices[0]
    dy = Fraction("11.1195")
    dx = _number(float(dy) * cos(radians(y0 / 10 - 90)))
    sites = []
    for alias, x, y in indices:
        # Use a wrapped signed offset and exact strides so adjoining boxes share edges.
        east = ((x - x0 + WIDTH // 2) % WIDTH - WIDTH // 2) * dx
        north = (y - y0) * dy
        bounds = (east - dx / 2, north - dy / 2, east + dx / 2, north + dy / 2)
        sites.append(CloudSite(alias, (east, north), bounds))
    return tuple(sites)


def _frame(valid, values, masks, gaps, supported, assume_cell_union):
    if not len(values) == len(masks) == len(gaps) == len(CLOUD_FIELDS):
        raise ValueError("expected four native cloud layers")
    fractions = []
    for value, masked, reason in zip(values, masks, gaps, strict=True):
        if type(masked) is not bool or masked != (value is None) or masked != bool(reason):
            raise ValueError("inconsistent native cloud mask")
        fraction = None if masked else _number(value)
        if fraction is not None and not 0 <= fraction <= 1:
            raise ValueError("invalid native cloud fraction")
        fractions.append(fraction)
    status = "missing"
    if None not in fractions:
        if not supported:
            raise ValueError("cloud value without native town centre support")
        low, middle, high, total = fractions
        if not max(low, middle, high) <= total <= low + middle + high:
            status = "impossible"
        else:
            status = "eligible" if assume_cell_union else "unsupported"
    return CloudFrame(valid, values, status == "eligible"), status


def read_cloud_inputs(index, *, run, revision, cutoff, cell_ids, start, end,
                      member_masses, assume_cell_union=False):
    """Load only the pinned revision and preserve each requested member's input mass.

    Pass cell IDs in ExpandedIndex town-alias order and explicit member->mass weights.
    The default withholds all joint laws. The flag enables a conditional common-area
    and total-as-union experiment on nominal projected cells.
    """
    cell_ids = tuple(cell_ids)
    if len(cell_ids) != len(ALIASES) or type(assume_cell_union) is not bool:
        raise ValueError("expected both town cells and an explicit boolean support flag")
    masses = {member: _number(mass) for member, mass in member_masses.items()}
    if (not masses or any(type(member) is not int or member not in MEMBERS for member in masses)
            or any(mass <= 0 for mass in masses.values()) or sum(masses.values()) > 1):
        raise ValueError("expected positive pinned member masses with subtotal at most one")
    origin, decision, first, last = map(stamp, (run, cutoff, start, end))
    hours = (last - first) // HOUR + 1
    if (not 1 <= hours <= 360 or first <= origin
            or any(value != value.replace(minute=0, second=0, microsecond=0)
                   for value in (origin, first, last))
            or not isinstance(revision, str) or not DIGEST.fullmatch(revision)):
        raise ValueError("expected a pinned revision and bounded hourly window after initialization")
    result = index.query(
        run=origin.isoformat(), revision=revision, cutoff=decision.isoformat(),
        cell_ids=cell_ids, fields=CLOUD_FIELDS, start=first.isoformat(), end=last.isoformat(),
    )
    instants = tuple(first + i * HOUR for i in range(hours))
    if (stamp(result["run"]) != origin or result["revision"] != revision
            or stamp(result["cutoff"]) != decision or tuple(result["members"]) != MEMBERS
            or tuple(result["fields"]) != CLOUD_FIELDS
            or tuple(map(stamp, result["valid"])) != instants
            or tuple(result["leads"]) != tuple((t - origin) // HOUR for t in instants)):
        raise ValueError("native cloud selection differs from the pin")
    sites = _sites(result["cells"], cell_ids)
    site_shapes = {site.name: site.bounds_km for site in sites}
    receipt = result["receipt"]
    expires = result["expires"]
    units = result["units"]
    if any(units[field] not in (None, "1") for field in CLOUD_FIELDS):
        raise ValueError("native cloud fraction unit must be dimensionless")
    has_eligible_parent = receipt is not None
    if has_eligible_parent and (
        not expires or stamp(expires) <= max(decision, datetime.now(timezone.utc))
        or not result["readiness"] or stamp(result["readiness"]) > stamp(receipt)
        or not origin <= stamp(receipt) <= decision
        or (result["release"] is not None and stamp(result["release"]) > decision)
        or any(units[field] != "1" for field in CLOUD_FIELDS)
    ):
        raise ValueError("native cloud parent availability or units are invalid")

    members, statuses = [], []
    for member, mass in masses.items():
        footprints = {alias: [] for alias in site_shapes}
        for valid, values, masks, gaps in zip(
            result["valid"], result["values"][member], result["masks"][member],
            result["gap_reasons"][member], strict=True,
        ):
            for alias, fields, masked, reasons in zip(
                ALIASES, zip(*values, strict=True), zip(*masks, strict=True),
                zip(*gaps, strict=True), strict=True,
            ):
                if not has_eligible_parent and any(value is not None for value in fields):
                    raise ValueError("cloud value without eligible receipt")
                frame, status = _frame(valid, fields, masked, reasons, alias in site_shapes,
                                       assume_cell_union)
                if alias in footprints:
                    footprints[alias].append(frame)
                statuses.append(FrameStatus(member, alias, valid, status, reasons))
        members.append(PinnedMember(
            result["source"], result["run"], revision, member, mass,
            tuple(Footprint(alias, site_shapes[alias], tuple(frames))
                  for alias, frames in footprints.items()),
        ))
    return CloudInputs(tuple(members), sites, tuple(statuses), result["cutoff"],
                       result["release"], result["readiness"], receipt, expires)
