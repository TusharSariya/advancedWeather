"""Direct cloud transmission along one resolved sightline and scenario."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
import math

from .ray_geometry import Segment


@dataclass(frozen=True)
class PathIdentity:
    site_id: str
    valid_time_utc: datetime
    scenario_id: str

    def __post_init__(self):
        if self.valid_time_utc.utcoffset() != timedelta(0):
            raise ValueError('Path valid time must use UTC')


@dataclass(frozen=True)
class SegmentSupport:
    segment: Segment
    known_optical_depth: float
    missing_extinction_layers: tuple[str, ...]

    @property
    def resolved(self):
        return self.segment.known and not self.missing_extinction_layers


@dataclass(frozen=True)
class PathExtinction:
    identity: PathIdentity
    provider_cover_fraction: float | None
    support: tuple[SegmentSupport, ...]
    known_optical_depth: float
    transmission: float | None
    transmission_bounds: tuple[float, float]
    intersects_cloud: bool | None


def integrate_path(
    identity: PathIdentity,
    segments: Iterable[Segment],
    extinction_per_km: Mapping[tuple[str, str], float],
    *,
    provider_cover_fraction: float | None = None,
) -> PathExtinction:
    """Integrate cloud depth over slant distances already resolved by geometry.

    Coefficients describe distinct, additive components keyed by cell and layer.
    Supply contiguous intervals from the observer, using explicit grid gaps or
    unknown layers for unresolved occupancy. A missing coefficient also leaves
    optical depth unknown. Provider fractional cover is descriptive metadata.
    """
    if provider_cover_fraction is not None and not 0 <= provider_cover_fraction <= 1:
        raise ValueError('Provider cover fraction must be between zero and one')

    support = []
    previous_exit_m = 0.0
    for segment in segments:
        if (segment.entry_m != previous_exit_m or not math.isfinite(segment.exit_m)
                or segment.exit_m <= segment.entry_m):
            raise ValueError('Segments must be ordered and contiguous from the observer')
        all_layers = segment.cloud_layers + segment.unknown_layers
        if len(set(all_layers)) != len(all_layers):
            raise ValueError('Layer names must be distinct within each segment')
        if segment.grid_gap is not None and all_layers:
            raise ValueError('A grid gap cannot contain assigned layers')
        if segment.grid_gap is None and segment.cell_id is None:
            raise ValueError('A segment without a cell must carry a grid gap')

        missing = []
        contributions = []
        for layer in segment.cloud_layers:
            coefficient = extinction_per_km.get((segment.cell_id, layer))
            if coefficient is None:
                missing.append(layer)
                continue
            if not math.isfinite(coefficient) or coefficient < 0:
                raise ValueError('Extinction per km must be finite and non-negative')
            contributions.append(coefficient * (segment.length_m / 1000))
        support.append(SegmentSupport(segment, math.fsum(contributions), tuple(missing)))
        previous_exit_m = segment.exit_m

    if not support:
        raise ValueError('Supply a nonempty path with explicit segment support')
    known_depth = math.fsum(item.known_optical_depth for item in support)
    upper = math.exp(-known_depth)
    resolved = all(item.resolved for item in support)
    intersects_cloud = any(item.segment.cloud_layers for item in support)
    geometry_resolved = all(item.segment.known for item in support)
    return PathExtinction(
        identity=identity,
        provider_cover_fraction=provider_cover_fraction,
        support=tuple(support),
        known_optical_depth=known_depth,
        transmission=upper if resolved else None,
        transmission_bounds=(upper if resolved else 0.0, upper),
        intersects_cloud=intersects_cloud if intersects_cloud or geometry_resolved else None,
    )
