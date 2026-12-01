"""The band rows measured in one session and how they fill the data table.

Every image contributes its band rows (one row = one protein across the
lanes).  Each row has a role: target, loading control or ignored.  Rows of the
same role are numbered as replicates in the order they appear, and the data
table is rebuilt from them whenever anything changes, so the table can never
disagree with the boxes on the images.

This module knows nothing about Qt.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

ROLE_TARGET = "target"
ROLE_LOADING = "loading"
ROLE_IGNORE = "ignore"
ROLES = (ROLE_TARGET, ROLE_LOADING, ROLE_IGNORE)

# What goes into the data table and the chart.
METRIC_NET = "net"   # band volume minus local background (default)
METRIC_RAW = "raw"   # band volume as measured
METRICS = (METRIC_NET, METRIC_RAW)
_METRIC_COLUMN = {METRIC_NET: "Net IntDen", METRIC_RAW: "IntDen"}

BACKGROUND_METHOD = "Local: median of the strips directly above and below each box"


def lane_ranges(lanes: list[int]) -> str:
    """Lane numbers as short text: [1, 2, 3, 5] → "1–3, 5"."""
    parts: list[str] = []
    ordered = sorted(set(int(lane) for lane in lanes))
    start = previous = None
    for lane in ordered + [None]:
        if start is None:
            start = previous = lane
        elif lane is not None and lane == previous + 1:
            previous = lane
        else:
            parts.append(str(start) if start == previous else f"{start}–{previous}")
            start = previous = lane
    return ", ".join(parts)


def _span(measurements: list[dict[str, Any]]) -> tuple[float, float, float, float] | None:
    """Left, top, right and bottom of the boxes of one row, or None when unknown."""
    boxes = [
        (float(m["box_x"]), float(m["box_y"]), float(m["box_width"]), float(m["box_height"]))
        for m in measurements
        if m.get("box_width") and m.get("box_height") and m.get("box_x") is not None
        and m.get("box_y") is not None
    ]
    if not boxes:
        return None
    return (
        min(x for x, _y, _w, _h in boxes), min(y for _x, y, _w, _h in boxes),
        max(x + w for x, _y, w, _h in boxes), max(y + h for _x, y, _w, h in boxes),
    )


def _side_by_side(first: list[dict[str, Any]], second: list[dict[str, Any]]) -> bool:
    """True when two rows of boxes sit next to each other at the same height."""
    a, b = _span(first), _span(second)
    if a is None or b is None:
        return False
    shared = min(a[3], b[3]) - max(a[1], b[1])
    if shared < 0.5 * min(a[3] - a[1], b[3] - b[1]):
        return False
    return a[2] <= b[0] + 1e-6 or b[2] <= a[0] + 1e-6


def _overlap(first: list[dict[str, Any]], second: list[dict[str, Any]]) -> float:
    """How much two rows of boxes cover the same place: 0 (apart) to 1 (the same)."""
    a, b = _span(first), _span(second)
    if a is None or b is None:
        return 0.0
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    if width <= 0 or height <= 0 or smaller <= 0:
        return 0.0
    return width * height / smaller


@dataclass
class BandRow:
    """One row of bands on one image, with its place in the experiment."""

    image_key: str
    image_name: str
    row_number: int                      # 1-based: Detect Band counts from the top, drawn rows in drawing order
    measurements: list[dict[str, Any]]   # one dict per box, left to right
    role: str = ROLE_TARGET
    replicate: int | None = None         # None for ignored rows
    name: str = ""

    @property
    def key(self) -> tuple[str, int]:
        return self.image_key, self.row_number

    @property
    def lane_count(self) -> int:
        return len(self.measurements)

    @property
    def band_numbers(self) -> list[int]:
        """The "#N" numbers shown above the boxes of this row on the image."""
        numbers: list[int] = []
        for m in self.measurements:
            label = str(m.get("band") or "")
            if label.startswith("#") and label[1:].isdigit():
                numbers.append(int(label[1:]))
        return numbers

    @property
    def band_span(self) -> str:
        """Those numbers as short text: "#1–#9", "#5", or "" when unknown."""
        numbers = self.band_numbers
        if not numbers:
            return ""
        first, last = min(numbers), max(numbers)
        return f"#{first}" if first == last else f"#{first}–#{last}"

    @property
    def saturated_lanes(self) -> list[int]:
        """Lane numbers whose box holds at least one saturated pixel."""
        return [
            int(m.get("lane", index))
            for index, m in enumerate(self.measurements, start=1)
            if int(m.get("Saturated") or 0) > 0
        ]

    def values(self, metric: str = METRIC_NET) -> dict[int, float | None]:
        """Lane number → value of the chosen metric (None when unavailable)."""
        column = _METRIC_COLUMN.get(metric, _METRIC_COLUMN[METRIC_NET])
        out: dict[int, float | None] = {}
        for index, m in enumerate(self.measurements, start=1):
            value = m.get(column)
            out[int(m.get("lane", index))] = None if value is None else float(value)
        return out


@dataclass
class _ImageEntry:
    key: str
    name: str
    order: float
    rows: list[list[dict[str, Any]]] = field(default_factory=list)


class QuantSession:
    """Band rows of all open images, their roles and the resulting table."""

    def __init__(self) -> None:
        self._images: dict[str, _ImageEntry] = {}
        self._role_overrides: dict[tuple[str, int], str] = {}
        self._names: dict[tuple[str, int], str] = {}
        self.metric = METRIC_NET

    # ── Images ────────────────────────────────────────────────────────────────

    def set_image_rows(
        self,
        image_key: str,
        image_name: str,
        rows: list[list[dict[str, Any]]],
        *,
        order: float = 0.0,
    ) -> None:
        """Replace the measured band rows of one image (top row first)."""
        entry = self._images.get(image_key)
        if entry is None:
            entry = _ImageEntry(image_key, image_name, float(order))
            self._images[image_key] = entry
        entry.name = image_name
        entry.order = float(order)
        new_rows = [list(row) for row in rows if row]
        self._keep_roles_through_renumbering(image_key, new_rows)
        entry.rows = new_rows
        self._drop_stale_keys(image_key, len(entry.rows))

    def _keep_roles_through_renumbering(
        self, image_key: str, new_rows: list[list[dict[str, Any]]]
    ) -> None:
        """Roles and names stay with the bands when the rows of an image are renumbered.

        A row that gets another number (the rows of the image were detected
        again, or one was added in between) keeps the role and name it showed,
        and a new row takes the role that is still missing (a loading control
        for a target, or the other way round) instead of whatever its place in
        the list would give it.
        """
        shown = self.rows()
        old_rows = [row for row in shown if row.image_key == image_key]
        if not old_rows or not new_rows:
            return
        # Best overlap first; between equals, the row that kept its number.
        pairs = sorted(
            (
                (-_overlap(old.measurements, new), abs(old_index - new_index), old_index, new_index)
                for old_index, old in enumerate(old_rows)
                for new_index, new in enumerate(new_rows)
            ),
        )
        old_of: dict[int, int] = {}
        taken: set[int] = set()
        for negative_score, _moved, old_index, new_index in pairs:
            if -negative_score < 0.5:
                break
            if new_index not in old_of and old_index not in taken:
                old_of[new_index] = old_index
                taken.add(old_index)
        if not old_of:
            return   # a fresh detection: nothing of the old rows is left
        if len(new_rows) == len(old_rows) and all(
            old_of.get(index) == index for index in range(len(new_rows))
        ):
            return   # same rows in the same places
        kept = [row for row in shown if row.image_key != image_key]
        kept += [old_rows[old_index] for old_index in old_of.values()]
        targets = sum(1 for row in kept if row.role == ROLE_TARGET)
        loadings = sum(1 for row in kept if row.role == ROLE_LOADING)
        roles: dict[int, str] = {
            new_index: old_rows[old_index].role for new_index, old_index in old_of.items()
        }
        for new_index, measurements in enumerate(new_rows):
            if new_index in roles:
                continue
            beside = next(
                (
                    roles[other] for other in sorted(roles)
                    if roles[other] != ROLE_IGNORE
                    and _side_by_side(new_rows[other], measurements)
                ),
                None,
            )
            role = beside or (ROLE_TARGET if targets <= loadings else ROLE_LOADING)
            roles[new_index] = role
            targets += role == ROLE_TARGET
            loadings += role == ROLE_LOADING
        for store in (self._role_overrides, self._names):
            for key in [k for k in store if k[0] == image_key]:
                del store[key]
        for new_index, role in roles.items():
            self._role_overrides[(image_key, new_index + 1)] = role
            old_index = old_of.get(new_index)
            if old_index is not None and old_rows[old_index].name:
                self._names[(image_key, new_index + 1)] = old_rows[old_index].name

    def remove_image(self, image_key: str) -> None:
        self._images.pop(image_key, None)
        self._drop_stale_keys(image_key, 0)

    def clear(self) -> None:
        self._images.clear()
        self._role_overrides.clear()
        self._names.clear()

    def _drop_stale_keys(self, image_key: str, row_count: int) -> None:
        for store in (self._role_overrides, self._names):
            for key in [k for k in store if k[0] == image_key and k[1] > row_count]:
                del store[key]

    # ── Roles and names ───────────────────────────────────────────────────────

    def set_role(self, image_key: str, row_number: int, role: str) -> None:
        if role not in ROLES:
            raise ValueError(f"Unknown role: {role}")
        self._role_overrides[(image_key, int(row_number))] = role

    def set_name(self, image_key: str, row_number: int, name: str) -> None:
        name = str(name).strip()
        key = (image_key, int(row_number))
        if name:
            self._names[key] = name
        else:
            self._names.pop(key, None)

    def remove_row(self, image_key: str, row_number: int) -> bool:
        """Drop one band row of an image.  False when there is no such row.

        The rows after it keep the role and name they showed: without that, a
        loading control would turn into a target once the target above it goes.
        """
        entry = self._images.get(image_key)
        number = int(row_number)
        if entry is None or not 1 <= number <= len(entry.rows):
            return False
        following = False
        for row in self.rows():
            if row.key == (image_key, number):
                following = True
            elif following:
                self._role_overrides.setdefault(row.key, row.role)
        del entry.rows[number - 1]
        for store in (self._role_overrides, self._names):
            store.pop((image_key, number), None)
            for key in sorted(k for k in store if k[0] == image_key and k[1] > number):
                store[(image_key, key[1] - 1)] = store.pop(key)
        return True

    # ── Rows ──────────────────────────────────────────────────────────────────

    def rows(self) -> list[BandRow]:
        """All band rows in order, with roles and replicate numbers filled in.

        A row without a chosen role alternates: it is a target unless a target
        is still waiting for its loading control.  That reads two rows on one
        blot, or a target image followed by its loading image, correctly.
        Groups of bands that sit side by side on one image (two sets of
        samples, replicates) take the same role and count as replicates.
        """
        out: list[BandRow] = []
        targets = 0
        loadings = 0
        for entry in sorted(self._images.values(), key=lambda e: (e.order, e.key)):
            beside_role: str | None = None
            previous: list[dict[str, Any]] | None = None
            for number, measurements in enumerate(entry.rows, start=1):
                key = (entry.key, number)
                role = self._role_overrides.get(key)
                if role is None and previous is not None and _side_by_side(previous, measurements):
                    # A second group of bands on the same line shows the same protein.
                    role = beside_role
                if role is None:
                    role = ROLE_TARGET if targets <= loadings else ROLE_LOADING
                previous = measurements
                beside_role = role if role != ROLE_IGNORE else None
                replicate: int | None = None
                if role == ROLE_TARGET:
                    targets += 1
                    replicate = targets
                elif role == ROLE_LOADING:
                    loadings += 1
                    replicate = loadings
                out.append(BandRow(
                    image_key=entry.key,
                    image_name=entry.name,
                    row_number=number,
                    measurements=measurements,
                    role=role,
                    replicate=replicate,
                    name=self._names.get(key, ""),
                ))
        return out

    def has_rows(self) -> bool:
        return any(entry.rows for entry in self._images.values())

    # ── Data table ────────────────────────────────────────────────────────────

    def table(self) -> dict[str, Any]:
        """Values for the data table: per replicate, a target and a loading row.

        ``{"lanes": n, "replicates": r, "target": [...], "loading": [...]}``
        where each list has ``r`` entries, each a list of ``n`` values (None
        for a lane without a usable value) or None when that row is missing.
        """
        rows = self.rows()
        used = [row for row in rows if row.role != ROLE_IGNORE]
        lanes = max(
            (max(row.values(self.metric), default=0) for row in used), default=0
        )
        replicates = max((row.replicate or 0 for row in used), default=0)
        target: list[list[float | None] | None] = [None] * replicates
        loading: list[list[float | None] | None] = [None] * replicates
        for row in used:
            values = row.values(self.metric)
            line = [values.get(lane) for lane in range(1, lanes + 1)]
            store = target if row.role == ROLE_TARGET else loading
            store[(row.replicate or 1) - 1] = line
        return {"lanes": lanes, "replicates": replicates, "target": target, "loading": loading}

    def warnings(self) -> list[tuple[str, dict[str, Any]]]:
        """Cautions about the current rows as ``(code, details)`` pairs.

        Codes: ``"saturated"`` (image, row, lanes), ``"lane_mismatch"``
        (replicate) and ``"separate_images"`` (replicate): target and loading
        control measured on different image files.
        """
        notes: list[tuple[str, dict[str, Any]]] = []
        rows = self.rows()
        for row in rows:
            if row.role == ROLE_IGNORE:
                continue
            lanes = row.saturated_lanes
            if lanes:
                notes.append(("saturated", {
                    "image": row.image_name,
                    "row": row.row_number,
                    "lanes": lane_ranges(lanes),
                }))
        by_replicate: dict[int, dict[str, BandRow]] = {}
        for row in rows:
            if row.replicate is not None:
                by_replicate.setdefault(row.replicate, {})[row.role] = row
        for replicate, pair in sorted(by_replicate.items()):
            if ROLE_TARGET in pair and ROLE_LOADING in pair:
                if pair[ROLE_TARGET].lane_count != pair[ROLE_LOADING].lane_count:
                    notes.append(("lane_mismatch", {"replicate": replicate}))
        return notes

    # ── Export ────────────────────────────────────────────────────────────────

    def records(self) -> list[dict[str, Any]]:
        """One flat record per measured box, traceable back to its image."""
        out: list[dict[str, Any]] = []
        role_names = {ROLE_TARGET: "Target", ROLE_LOADING: "Loading control", ROLE_IGNORE: "Ignored"}
        for row in self.rows():
            for index, m in enumerate(row.measurements, start=1):
                out.append({
                    "Image": row.image_name,
                    "Row": row.row_number,
                    "Row name": row.name,
                    "Role": role_names[row.role],
                    "Replicate": row.replicate,
                    "Lane": int(m.get("lane", index)),
                    "Box x": m.get("box_x"),
                    "Box y": m.get("box_y"),
                    "Box width": m.get("box_width"),
                    "Box height": m.get("box_height"),
                    "Area (px)": m.get("Area"),
                    "Mean": m.get("Mean"),
                    "Min": m.get("Min"),
                    "Max": m.get("Max"),
                    "Raw volume (IntDen)": m.get("IntDen"),
                    "Background (per px)": m.get("Background"),
                    "Net volume (Net IntDen)": m.get("Net IntDen"),
                    "Saturated pixels": m.get("Saturated"),
                })
        return out
