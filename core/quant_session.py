"""The band rows measured in one session and how they fill the data table.

Every image contributes its band rows (one row = one protein across the
lanes).  Each row has a role: target, loading control or ignored, and may be
given the name of its protein.  Rows of one protein are numbered as replicates
in the order they appear (rows without a name count as one protein per role),
each target protein says what it is divided by, and the data table of a
protein is rebuilt from the rows whenever anything changes, so the table can
never disagree with the boxes on the images.

This module knows nothing about Qt.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.measure import ANCHOR_SHOULDER, BACKGROUND_METHODS, METHOD_PROFILE, METHOD_STRIPS

ROLE_TARGET = "target"
ROLE_LOADING = "loading"
ROLE_IGNORE = "ignore"
ROLES = (ROLE_TARGET, ROLE_LOADING, ROLE_IGNORE)

# What goes into the data table and the chart.
METRIC_NET = "net"   # band volume minus local background (default)
METRIC_RAW = "raw"   # band volume as measured
METRIC_MEAN = "mean"  # mean pixel value of the box (raw volume ÷ area, background included)
_METRIC_COLUMN = {METRIC_NET: "Net IntDen", METRIC_RAW: "IntDen", METRIC_MEAN: "Mean"}
# The one value the data table and the chart offer.  The raw volume and the
# mean stay in the exported tables, for checking; a file saved with one of
# them chosen opens with the band intensity.
METRICS = (METRIC_NET,)
# As the screen names them, and as a sentence does.  "Band intensity" is the
# net volume: the area of the peak above the baseline, as the Gel Analyzer of
# ImageJ reports under "Area".
METRIC_LABEL = {METRIC_NET: "Band intensity", METRIC_RAW: "Raw volume", METRIC_MEAN: "Mean"}
METRIC_TEXT = {
    METRIC_NET: "band intensity", METRIC_RAW: "raw volume", METRIC_MEAN: "mean pixel value",
}

BACKGROUND_METHOD_TEXT = {
    METHOD_PROFILE: (
        "Lane profile: the mean pixel value of every row across the box, for the rows of the "
        "box and the rows above and below it (up to 3.5 widths of the bands of the row from the "
        "middle of the box; half the box height beyond the box where a stronger band is "
        "close); a straight baseline is drawn under "
        "the band from the valley above it to the valley below it (where the profile keeps "
        "falling instead, to the point at which the line touches the profile from below; "
        "for a band beside a stronger band, to the step where its fall stops and then goes "
        "on, at the same distance from the band in the lanes of its row; "
        "where the band leans on a stronger band with no dip between them, a level line from "
        "the other end, cut off at the box edge; where the top of that stronger band lies 3 "
        "rows or more outside the box, the box stands on its tail and the baseline is the "
        "lowest line under the lane profile between the two ends, so that the tail itself is "
        "not counted; in a band row beside a stronger band the ends of the baseline are "
        "read on the unsmoothed lane profile, at its lowest row within one row of each end) "
        "and the band intensity is what stands above it"
    ),
    METHOD_STRIPS: (
        "Strips (as in version 1.0): median of the strips directly above and below each box; "
        "where the two differ by more than twice their noise, the strip with less signal "
        "alone, or the level midway between them where strips beyond show the membrane itself "
        "to slope across the box"
    ),
}
# Names of the two ways in menus and tables.
BACKGROUND_METHOD_NAME = {
    METHOD_PROFILE: "Lane profile",
    METHOD_STRIPS: "Strips (version 1.0)",
}


def background_method_text(method: str) -> str:
    return BACKGROUND_METHOD_TEXT.get(method, BACKGROUND_METHOD_TEXT[METHOD_PROFILE])


# "Divide by" of a target protein that is reported as measured.
REFERENCE_NONE = "none"


def name_key(name: str) -> str:
    """Two spellings of one protein name ("pERK ", "perk") are the same protein."""
    return " ".join(str(name or "").split()).casefold()


def protein_id(role: str, name: str = "") -> str:
    """What a protein is known by in the session: its role and its name."""
    return f"{role}:{name_key(name)}"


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


def net_range_percent(
    measurement: dict[str, Any], low_key: str = "Net low", high_key: str = "Net high",
) -> float | None:
    """Half the spread of the net volume under small box changes, in percent of it."""
    net, low, high = (measurement.get(key) for key in ("Net IntDen", low_key, high_key))
    if net is None or low is None or high is None or float(net) <= 0:
        return None
    return round((float(high) - float(low)) / 2.0 / float(net) * 100.0, 1)


# A box whose net volume moves by this much (± percent) when it is redrawn a
# pixel or two away is named in the notices: its number depends on the box.
WIDE_RANGE_PERCENT = 20.0
# ... and when that range is more than this many times the range from moving
# the sides of the box only, the value depends on where the box begins and
# ends: the band stands on a slope, such as the tail of a stronger band.
TOP_BOTTOM_TIMES = 3.0

# The net volume by the other background method, in the export only.
OTHER_METHOD_COLUMN = {
    METHOD_PROFILE: "Band intensity, strips method (for comparison)",
    METHOD_STRIPS: "Band intensity, lane profile (for comparison)",
}


@dataclass
class BandRow:
    """One row of bands on one image, with its place in the experiment."""

    image_key: str
    image_name: str
    row_number: int                      # 1-based: Detect Band counts from the top, drawn rows in drawing order
    measurements: list[dict[str, Any]]   # one dict per box, left to right
    role: str = ROLE_TARGET
    replicate: int | None = None         # None for ignored rows
    name: str = ""                       # the protein, as typed ("" until named)
    divided_by: tuple[str, int] | None = None   # key of the row this target is divided by
    variant: str = ""                    # tells unnamed proteins of one role apart (see _numbered_rows)

    @property
    def key(self) -> tuple[str, int]:
        return self.image_key, self.row_number

    @property
    def protein(self) -> str:
        """The protein this row belongs to (see ``protein_id``); "" when ignored."""
        return "" if self.role == ROLE_IGNORE else protein_id(self.role, self.name) + self.variant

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

    @property
    def empty_bands(self) -> list[str]:
        """The boxes ("#7") in which no band stands out of the background."""
        return [
            str(m.get("band") or f"#{index}")
            for index, m in enumerate(self.measurements, start=1)
            if m.get("band_seen") is False
        ]

    @property
    def cut_bands(self) -> list[str]:
        """The boxes ("#7") whose band reaches past the top and bottom of the box."""
        return [
            str(m.get("band") or f"#{index}")
            for index, m in enumerate(self.measurements, start=1)
            if m.get("Cuts band") and m.get("band_seen") is not False
        ]

    @property
    def wide_bands(self) -> list[str]:
        """The boxes ("#7") whose band goes on past the left or right edge of the box."""
        return [
            str(m.get("band") or f"#{index}")
            for index, m in enumerate(self.measurements, start=1)
            if any(m.get("Band wider") or ()) and m.get("band_seen") is not False
        ]

    @property
    def double_bands(self) -> list[str]:
        """The boxes ("#7") with a second band of similar strength in or beside them."""
        return [
            str(m.get("band") or f"#{index}")
            for index, m in enumerate(self.measurements, start=1)
            if m.get("second_band") and m.get("band_seen") is not False
        ]

    @property
    def joined_bands(self) -> list[str]:
        """The boxes ("#7") that hold two bands close together, measured as one."""
        return [
            str(m.get("band") or f"#{index}")
            for index, m in enumerate(self.measurements, start=1)
            if m.get("Joined bands") and m.get("band_seen") is not False
        ]

    @property
    def blank_lanes(self) -> set[int]:
        """The lanes whose box measures no more than empty membrane does."""
        return {
            int(m.get("lane", index))
            for index, m in enumerate(self.measurements, start=1)
            if m.get("Below blank")
        }

    @property
    def blank_bands(self) -> list[str]:
        """The boxes ("#7") that measure no more than empty membrane does."""
        return [
            str(m.get("band") or f"#{index}")
            for index, m in enumerate(self.measurements, start=1)
            if m.get("Below blank")
        ]

    @property
    def caution_bands(self) -> list[str]:
        """The boxes ("#7") above the blank limit but under four times the limit."""
        from core.blank import TIER_CAUTION

        return [
            str(m.get("band") or f"#{index}")
            for index, m in enumerate(self.measurements, start=1)
            if m.get("Blank tier") == TIER_CAUTION
        ]

    def _top_and_bottom_rule(self, m: dict[str, Any]) -> tuple[float, float, bool] | None:
        """(full range, sides-only range, near a stronger band) where the rule holds.

        The rule: the range is ``WIDE_RANGE_PERCENT`` or more and more than
        ``TOP_BOTTOM_TIMES`` the sides-only range, so the value hangs on the
        top and bottom of the box.
        """
        if m.get("band_seen") is False:
            return None
        spread = net_range_percent(m)
        sides = net_range_percent(m, "Net side low", "Net side high")
        if spread is None or sides is None or spread < WIDE_RANGE_PERCENT:
            return None
        if not spread > TOP_BOTTOM_TIMES * sides:
            return None
        near = bool(m.get("Near stronger")) or ANCHOR_SHOULDER in str(m.get("Background from") or "")
        return spread, sides, near

    def _depends_on_top_and_bottom(self, m: dict[str, Any]) -> tuple[float, float] | None:
        """(full range, sides-only range) of a box near a stronger band whose value hangs on its top and bottom."""
        found = self._top_and_bottom_rule(m)
        return (found[0], found[1]) if found is not None and found[2] else None

    def _ranges_where(self, near: bool) -> list[tuple[str, float, float]]:
        out: list[tuple[str, float, float]] = []
        for index, m in enumerate(self.measurements, start=1):
            found = self._top_and_bottom_rule(m)
            if found is not None and found[2] == near:
                out.append((str(m.get("band") or f"#{index}"), found[0], found[1]))
        return out

    @property
    def sloped_bands(self) -> list[tuple[str, float, float]]:
        """Boxes near a stronger band whose value depends on where the box begins and ends.

        ``(name, full range, sides-only range)`` of every box near a stronger
        band (``measure.stronger_band_nearby``, or a baseline cut at the box
        edge) whose range is ``WIDE_RANGE_PERCENT`` or more and more than
        ``TOP_BOTTOM_TIMES`` its sides-only range (lane profile only: the
        strips have no such range).
        """
        return self._ranges_where(True)

    @property
    def low_boxes(self) -> list[tuple[str, float, float]]:
        """Boxes that are low for their band, or do not sit in the middle of it.

        The same rule as ``sloped_bands`` with no stronger band near: the
        value changes when the top or bottom of the box is moved because the
        box holds too little of its own band.
        """
        return self._ranges_where(False)

    @property
    def unsteady_bands(self) -> list[str]:
        """The boxes ("#7") whose net volume depends much on where the box sits.

        A box named in ``sloped_bands`` is not named here again.
        """
        out: list[str] = []
        for index, m in enumerate(self.measurements, start=1):
            if m.get("band_seen") is False or self._top_and_bottom_rule(m) is not None:
                continue
            spread = net_range_percent(m)
            if spread is not None and spread >= WIDE_RANGE_PERCENT:
                out.append(str(m.get("band") or f"#{index}"))
        return out

    def unusable_lanes(self, metric: str = METRIC_NET) -> list[int]:
        """Lanes of this row that nothing can be divided by.

        A box in which no band is seen measures noise, and so does one whose
        value is zero or below: dividing by it gives a huge or negative
        ratio that means nothing.
        """
        values = self.values(metric)
        out: list[int] = []
        for index, m in enumerate(self.measurements, start=1):
            lane = int(m.get("lane", index))
            value = values.get(lane)
            if (
                m.get("band_seen") is False or m.get("Below blank")
                or (value is not None and value <= 0)
            ):
                out.append(lane)
        return out

    def values(self, metric: str = METRIC_NET) -> dict[int, float | None]:
        """Lane number → value of the chosen metric (None when unavailable)."""
        column = _METRIC_COLUMN.get(metric, _METRIC_COLUMN[METRIC_NET])
        out: dict[int, float | None] = {}
        for index, m in enumerate(self.measurements, start=1):
            value = m.get(column)
            out[int(m.get("lane", index))] = None if value is None else float(value)
        return out


@dataclass
class Protein:
    """The rows of one protein, in the order they appear (one row per replicate)."""

    role: str
    name: str                            # as typed on its first row, "" when unnamed
    rows: list[BandRow] = field(default_factory=list)
    variant: str = ""

    @property
    def id(self) -> str:
        return protein_id(self.role, self.name) + self.variant


@dataclass
class _ImageEntry:
    key: str
    name: str
    order: float
    rows: list[list[dict[str, Any]]] = field(default_factory=list)
    # What was noticed beside the boxes: {"row", "side"} entries.
    unboxed: list[dict[str, Any]] = field(default_factory=list)


class QuantSession:
    """Band rows of all open images, their roles and the resulting table."""

    def __init__(self) -> None:
        self._images: dict[str, _ImageEntry] = {}
        self._role_overrides: dict[tuple[str, int], str] = {}
        self._names: dict[tuple[str, int], str] = {}
        # Target protein → what it is divided by (a protein id or REFERENCE_NONE).
        self._references: dict[str, str] = {}
        # Image → the role its band rows take while none was chosen for them:
        # the blot that was the loading control of a densitometry saved under
        # a name is the loading control of the next one (gui.main_window_saved).
        self.role_hints: dict[str, str] = {}
        self.metric = METRIC_NET
        # How the background of every box is found (see core.measure).
        self.background_method = METHOD_PROFILE

    # ── Images ────────────────────────────────────────────────────────────────

    def set_image_rows(
        self,
        image_key: str,
        image_name: str,
        rows: list[list[dict[str, Any]]],
        *,
        order: float = 0.0,
        unboxed: list[dict[str, Any]] | None = None,
    ) -> None:
        """Replace the measured band rows of one image (top row first).

        ``unboxed`` names the places beside the rows where a band is seen but
        nothing is boxed (``core.box_notes.unboxed_bands``; given only when the app
        counted the lanes itself).
        """
        entry = self._images.get(image_key)
        if entry is None:
            entry = _ImageEntry(image_key, image_name, float(order))
            self._images[image_key] = entry
        entry.name = image_name
        entry.order = float(order)
        new_rows = [list(row) for row in rows if row]
        self._keep_roles_through_renumbering(image_key, new_rows)
        entry.rows = new_rows
        entry.unboxed = [dict(note) for note in (unboxed or []) if new_rows]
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
        shown = self._numbered_rows()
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
        self._references.clear()
        self.role_hints = {}

    def _drop_stale_keys(self, image_key: str, row_count: int) -> None:
        for store in (self._role_overrides, self._names):
            for key in [k for k in store if k[0] == image_key and k[1] > row_count]:
                del store[key]

    # ── Saved with an experiment ──────────────────────────────────────────────

    def export_state(self) -> dict[str, Any]:
        """What the user chose, apart from the measurements: for an experiment file.

        Per image, the role and name given to its rows; and what each target
        protein is divided by.  Rows whose role was never chosen are left
        out, so they still follow the usual order after reopening.
        """
        images: dict[str, dict[str, dict[str, str]]] = {}
        for store, label in ((self._role_overrides, "roles"), (self._names, "names")):
            for (image_key, row_number), value in store.items():
                if image_key in self._images:
                    images.setdefault(image_key, {"roles": {}, "names": {}})[label][
                        str(row_number)
                    ] = value
        # A role a row has from its blot (``role_hints``) is a role it keeps.
        for image_key, role in self.role_hints.items():
            entry = self._images.get(image_key)
            if entry is None or role not in ROLES:
                continue
            for row_number in range(1, len(entry.rows) + 1):
                if (image_key, row_number) not in self._role_overrides:
                    images.setdefault(image_key, {"roles": {}, "names": {}})["roles"][
                        str(row_number)
                    ] = role
        return {
            "metric": self.metric,
            "background_method": self.background_method,
            "references": dict(self._references),
            "images": images,
        }

    def import_state(self, state: dict[str, Any], image_keys: dict[str, str] | None = None) -> None:
        """Take back what ``export_state`` gave; the images must be measured already.

        ``image_keys`` maps the image keys of the saved state to the keys the
        images have now (they are opened from another place).
        """
        image_keys = image_keys or {}
        if state.get("metric") in METRICS:
            self.metric = state["metric"]
        if state.get("background_method") in BACKGROUND_METHODS:
            self.background_method = state["background_method"]
        for saved_key, chosen in (state.get("images") or {}).items():
            image_key = image_keys.get(saved_key, saved_key)
            entry = self._images.get(image_key)
            if entry is None:
                continue
            for store, label in ((self._role_overrides, "roles"), (self._names, "names")):
                for key in [k for k in store if k[0] == image_key]:
                    del store[key]
                for row_number, value in (chosen.get(label) or {}).items():
                    number = int(row_number)
                    if not 1 <= number <= len(entry.rows):
                        continue
                    if label == "roles" and value not in ROLES:
                        continue
                    store[(image_key, number)] = str(value)
        self._references = {
            str(target): str(reference)
            for target, reference in (state.get("references") or {}).items()
        }

    def choices(self, image_key: str) -> dict[str, Any]:
        """Roles and names chosen for one image, and every "Divide by": for Undo."""
        return {
            "roles": {key[1]: value for key, value in self._role_overrides.items()
                      if key[0] == image_key},
            "names": {key[1]: value for key, value in self._names.items()
                      if key[0] == image_key},
            "references": dict(self._references),
        }

    def restore_choices(self, image_key: str, choices: dict[str, Any]) -> None:
        """Take back what ``choices`` gave, once the image is measured again.

        A "Divide by" picked since then stays as it is; one that went with a
        row that was deleted comes back.
        """
        entry = self._images.get(image_key)
        row_count = len(entry.rows) if entry is not None else 0
        for store, label in ((self._role_overrides, "roles"), (self._names, "names")):
            for key in [k for k in store if k[0] == image_key]:
                del store[key]
            for row_number, value in (choices.get(label) or {}).items():
                if 1 <= int(row_number) <= row_count:
                    store[(image_key, int(row_number))] = value
        self._references = {**(choices.get("references") or {}), **self._references}

    # ── Roles and names ───────────────────────────────────────────────────────

    def set_role(self, image_key: str, row_number: int, role: str) -> None:
        if role not in ROLES:
            raise ValueError(f"Unknown role: {role}")
        self._role_overrides[(image_key, int(row_number))] = role

    def set_name(self, image_key: str, row_number: int, name: str) -> None:
        """Name the protein of one band row ("" takes the name away)."""
        name = " ".join(str(name).split())
        key = (image_key, int(row_number))
        before = next((row for row in self._numbered_rows() if row.key == key), None)
        if name:
            self._names[key] = name
        else:
            self._names.pop(key, None)
        if before is None or before.role == ROLE_IGNORE:
            return
        old_id = before.protein
        new_id = protein_id(before.role, name) + ("" if name else before.variant)
        if old_id == new_id or any(row.protein == old_id for row in self._numbered_rows()):
            return
        # The protein was renamed as a whole: what was said about it stays true.
        if old_id in self._references:
            self._references.setdefault(new_id, self._references.pop(old_id))
        for target, reference in list(self._references.items()):
            if reference == old_id:
                self._references[target] = new_id

    def import_references(self, references: dict[str, str]) -> None:
        """Every "Divide by" as it was kept with a saved densitometry."""
        self._references = {str(key): str(value) for key, value in (references or {}).items()}

    def set_reference(self, target: str, reference: str | None) -> None:
        """What a target protein is divided by.

        ``target`` and ``reference`` are protein ids; ``REFERENCE_NONE`` reports
        the target as measured, and None goes back to the usual choice (the
        loading control on the same image).
        """
        if reference is None:
            self._references.pop(target, None)
        else:
            self._references[target] = str(reference)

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
        """All band rows in order, with roles, replicate numbers and partners.

        A row without a chosen role alternates: it is a target unless a target
        is still waiting for its loading control.  That reads two rows on one
        blot, or a target image followed by its loading image, correctly.
        Groups of bands that sit side by side on one image (two sets of
        samples, replicates) take the same role and count as replicates.

        Replicates are counted per protein: rows with the same name (and all
        rows of a role that have no name) are replicates of one protein.  Each
        target row is paired with the row it is divided by.
        """
        rows = self._numbered_rows()
        partners = self._partners(rows)
        for row in rows:
            row.divided_by = partners.get(row.key)
        return rows

    def _numbered_rows(self) -> list[BandRow]:
        """Rows with their roles and replicate numbers, not yet paired."""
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
                if role is None and self.role_hints.get(entry.key) in ROLES:
                    role = self.role_hints[entry.key]
                if role is None:
                    role = ROLE_TARGET if targets <= loadings else ROLE_LOADING
                previous = measurements
                beside_role = role if role != ROLE_IGNORE else None
                targets += role == ROLE_TARGET
                loadings += role == ROLE_LOADING
                out.append(BandRow(
                    image_key=entry.key,
                    image_name=entry.name,
                    row_number=number,
                    measurements=measurements,
                    role=role,
                    name=self._names.get(key, ""),
                ))
        # Rows without a name are one protein only while they have the same
        # number of lanes: a blot of three lanes is no replicate of a blot of
        # nine (Skye, Dec 31 2026: two pairs of blots open at once were made
        # one table of two replicates).  One lane more or less is still the
        # same experiment (a lane without a box).  The first number of lanes
        # met keeps the plain id; the others are proteins of their own.  A
        # name typed by the user says which rows belong together, whatever
        # their lanes.
        lane_groups: dict[str, list[int]] = {}
        for row in out:
            if row.role == ROLE_IGNORE or row.name or not row.lane_count:
                continue
            groups = lane_groups.setdefault(row.role, [])
            lanes = next((n for n in groups if abs(n - row.lane_count) <= 1), None)
            if lanes is None:
                lanes = row.lane_count
                groups.append(lanes)
            if lanes != groups[0]:
                # Two spaces: no typed name holds them (see ``name_key``).
                row.variant = f"  {lanes} lanes"
        counted: dict[str, int] = {}
        for row in out:
            if row.role != ROLE_IGNORE:
                counted[row.protein] = counted.get(row.protein, 0) + 1
                row.replicate = counted[row.protein]
        return out

    # ── Proteins ──────────────────────────────────────────────────────────────

    @staticmethod
    def _proteins_of(rows: list[BandRow]) -> dict[str, Protein]:
        proteins: dict[str, Protein] = {}
        for row in rows:
            if row.role == ROLE_IGNORE:
                continue
            protein = proteins.get(row.protein)
            if protein is None:
                protein = proteins[row.protein] = Protein(row.role, row.name, variant=row.variant)
            protein.rows.append(row)
        return proteins

    def proteins(self, role: str | None = None) -> list[Protein]:
        """The proteins of the session in the order they first appear."""
        found = self._proteins_of(self.rows()).values()
        return [protein for protein in found if role is None or protein.role == role]

    def _reference_of(self, target: Protein, proteins: dict[str, Protein]) -> str | None:
        """The protein id a target is divided by, or None when it is not divided."""
        chosen = self._references.get(target.id)
        if chosen == REFERENCE_NONE:
            return None
        if chosen and chosen != target.id and chosen in proteins:
            return chosen
        # The usual choice: a loading control on the same image, else the first one.
        loadings = [protein for protein in proteins.values() if protein.role == ROLE_LOADING]
        images = {row.image_key for row in target.rows}
        for loading in loadings:
            if any(row.image_key in images for row in loading.rows):
                return loading.id
        # Else one with as many lanes: the loading blot of a target blot of nine lanes has nine.
        lanes = {row.lane_count for row in target.rows}
        for loading in loadings:
            if any(abs(row.lane_count - count) <= 1 for row in loading.rows for count in lanes):
                return loading.id
        return loadings[0].id if loadings else None

    def reference(self, target: str) -> str | None:
        """What the target protein ``target`` is divided by (a protein id), or None."""
        proteins = self._proteins_of(self._numbered_rows())
        protein = proteins.get(target)
        if protein is None or protein.role != ROLE_TARGET:
            return None
        return self._reference_of(protein, proteins)

    def reference_choices(self, target: str) -> list[Protein]:
        """Everything a target protein can be divided by: loading controls, then other targets."""
        proteins = self._proteins_of(self._numbered_rows())
        others = [protein for protein in proteins.values() if protein.id != target]
        return (
            [protein for protein in others if protein.role == ROLE_LOADING]
            + [protein for protein in others if protein.role == ROLE_TARGET]
        )

    def _partners(self, rows: list[BandRow]) -> dict[tuple[str, int], tuple[str, int]]:
        """Target row → the row it is divided by.

        A target row takes the row of its reference protein on the same image
        (the first with the first, when an image holds several groups).  Rows
        left without one take, in order, the reference rows of images that
        show no row of the target: a target image followed by its loading image.
        """
        proteins = self._proteins_of(rows)
        partners: dict[tuple[str, int], tuple[str, int]] = {}
        for target in proteins.values():
            if target.role != ROLE_TARGET:
                continue
            reference = self._reference_of(target, proteins)
            if reference is None:
                continue
            candidates = proteins[reference].rows
            used: set[tuple[str, int]] = set()
            met: dict[str, int] = {}
            waiting: list[BandRow] = []
            for row in target.rows:
                here = [other for other in candidates if other.image_key == row.image_key]
                position = met.get(row.image_key, 0)
                met[row.image_key] = position + 1
                if position < len(here):
                    partners[row.key] = here[position].key
                    used.add(here[position].key)
                else:
                    waiting.append(row)
            elsewhere = [
                other for other in candidates
                if other.key not in used and other.image_key not in met
            ]
            for row, other in zip(waiting, elsewhere):
                partners[row.key] = other.key
        return partners

    def has_rows(self) -> bool:
        return any(entry.rows for entry in self._images.values())

    # ── Data table ────────────────────────────────────────────────────────────

    def _table_pairs(self, protein: str | None = None):
        """The rows of the data table of one target protein, and its number of lanes.

        One (target row, the row it is divided by) pair per replicate; either
        may be None.
        """
        rows = self.rows()
        by_key = {row.key: row for row in rows}
        proteins = self._proteins_of(rows)
        targets = [p for p in proteins.values() if p.role == ROLE_TARGET]
        chosen = proteins.get(protein) if protein else (targets[0] if targets else None)
        if chosen is not None and chosen.role == ROLE_TARGET:
            pairs = [(row, by_key.get(row.divided_by)) for row in chosen.rows]
            if not protein:
                # Loading rows nothing is divided by are still shown, as before.
                taken = {row.divided_by for row in chosen.rows}
                reference = self._reference_of(chosen, proteins)
                spare = [
                    row for row in (proteins[reference].rows if reference else [])
                    if row.key not in taken
                ]
                pairs += [(None, row) for row in spare]
        else:
            loadings = [p for p in proteins.values() if p.role == ROLE_LOADING]
            pairs = [(None, row) for row in (loadings[0].rows if loadings else [])]
        used = [row for pair in pairs for row in pair if row is not None]
        lanes = max(
            (max(row.values(self.metric), default=0) for row in used), default=0
        )
        return pairs, lanes

    def table_rows(self, protein: str | None = None) -> list[tuple[BandRow | None, BandRow | None]]:
        """The band rows behind each replicate of ``table()``: (target row, row it is divided by)."""
        return self._table_pairs(protein)[0]

    def table(self, protein: str | None = None) -> dict[str, Any]:
        """Values for the data table of one target protein (the first by default).

        ``{"lanes": n, "replicates": r, "target": [...], "loading": [...],
        "below_blank": [...]}``
        where each list has ``r`` entries, each a list of ``n`` values (None
        for a lane without a usable value) or None when that row is missing.
        "loading" holds the rows the target is divided by, whatever they are.
        """
        pairs, lanes = self._table_pairs(protein)

        def line(row: BandRow | None, *, reference: bool = False) -> list[float | None] | None:
            if row is None:
                return None
            values = row.values(self.metric)
            # A reference without a band is left empty: no ratio is made from it.
            unusable = set(row.unusable_lanes(self.metric)) if reference else set()
            return [
                None if lane in unusable else values.get(lane) for lane in range(1, lanes + 1)
            ]

        return {
            "lanes": lanes,
            "replicates": len(pairs),
            "target": [line(row) for row, _partner in pairs],
            "loading": [
                line(partner, reference=row is not None) for row, partner in pairs
            ],
            # Target lanes that are not above blank: they keep their value and
            # their bar, and the table and the chart mark them.
            "below_blank": [
                [lane in row.blank_lanes for lane in range(1, lanes + 1)]
                if row is not None and self.metric == METRIC_NET else None
                for row, _partner in pairs
            ],
        }

    def box_values(self, protein: str | None = None) -> dict[str, Any]:
        """Every kind of value of the target boxes of ``table()``, row by row.

        ``{"box_values": {metric: [...]}, "net_below_blank": [...],
        "dark_bands": bool}``.  Each metric (net volume, raw volume, mean) has
        one entry per replicate of ``table()``: the value of every lane as in
        the Band rows list, or None without a target row.  They do not depend
        on the metric the table shows, so the chart can show another one.
        "net_below_blank" marks the lanes whose net volume is not above
        blank.  "dark_bands" is True when a target row lies on an image with
        dark bands on a light ground: there a stronger band has a lower mean.
        """
        pairs, lanes = self._table_pairs(protein)

        def lines(metric: str) -> list[list[float | None] | None]:
            out: list[list[float | None] | None] = []
            for row, _partner in pairs:
                values = None if row is None else row.values(metric)
                out.append(
                    None if values is None
                    else [values.get(lane) for lane in range(1, lanes + 1)]
                )
            return out

        return {
            "box_values": {metric: lines(metric) for metric in METRICS},
            "net_below_blank": [
                None if row is None
                else [lane in row.blank_lanes for lane in range(1, lanes + 1)]
                for row, _partner in pairs
            ],
            "dark_bands": any(
                m.get("light_on_dark") is False
                for row, _partner in pairs if row is not None for m in row.measurements
            ),
        }

    def describe(self, protein: str | None = None) -> dict[str, Any]:
        """Names for the data table of one target protein (the first by default).

        ``{"id", "name", "reference", "reference_name", "reference_role",
        "unnormalized", "divided", "choices"}``; "reference" is None when there
        is nothing to divide by, and "unnormalized" is True when that was
        chosen (Divide by: Nothing).

        "divided" says whether the table and the chart divide the target: they
        do whenever it has something to be divided by.  A target with nothing
        to divide it by (no loading control was measured, or Divide by:
        Nothing) is shown as it was measured.  "choices" is everything the
        target can be divided by, as ``(protein id, role, name)``, the loading
        controls first.
        """
        proteins = self._proteins_of(self._numbered_rows())
        targets = [p for p in proteins.values() if p.role == ROLE_TARGET]
        chosen = proteins.get(protein) if protein else (targets[0] if targets else None)
        if chosen is None or chosen.role != ROLE_TARGET:
            return {"id": None, "name": "", "reference": None, "reference_name": "",
                    "reference_role": None, "unnormalized": False, "divided": True,
                    "choices": []}
        reference = self._reference_of(chosen, proteins)
        other = proteins.get(reference) if reference else None
        return {
            "id": chosen.id,
            "name": chosen.name,
            "reference": reference,
            "reference_name": other.name if other else "",
            "reference_role": other.role if other else None,
            "unnormalized": self._references.get(chosen.id) == REFERENCE_NONE,
            "divided": reference is not None,
            "choices": [
                (choice.id, choice.role, choice.name)
                for choice in self.reference_choices(chosen.id)
            ],
        }

    def warnings(self) -> list[tuple[str, dict[str, Any]]]:
        """Cautions about the current rows as ``(code, details)`` pairs.

        Codes: ``"saturated"`` (image, row, lanes); ``"no_band"`` (image, row,
        bands): boxes in which no band stands out of the background;
        ``"below_blank"`` (image, row, bands): boxes that measure no more than
        empty membrane (they keep their value; a row without a blank
        limit is not a notice, the export says it); ``"blank_caution"`` (image,
        row, bands): boxes above the blank limit but under four times the limit;
        ``"lane_mismatch"``
        (replicate, and protein when it has a name): a target row and the row
        it is divided by have different numbers of lanes; ``"separate_images"``
        (the same details): the two were measured on different image files;
        ``"no_partner"`` (image, row, and protein when named): a target row
        with nothing to divide it by although its protein is divided;
        ``"wide_band"`` (image, row, bands): boxes whose band goes on past
        their left or right edge;
        ``"cut_band"`` (image, row, bands): boxes whose band reaches past
        their top and bottom; ``"no_ratio"`` (image, row, lanes): lanes of a
        row something is divided by that hold no band or measure zero or
        less, so no ratio is calculated for them; ``"second_band"`` (image,
        row, bands): boxes with a second band of similar strength in or right
        beside them; ``"joined_bands"`` (image, row, bands): boxes that hold
        two tops close together, measured as one band; ``"wide_range"`` (image, row, bands): boxes whose net
        volume changes by ``WIDE_RANGE_PERCENT`` or more when redrawn a pixel
        or two away; ``"low_box"`` (image, row, bands, full, sides): boxes that
        are low for their band; ``"on_slope"`` (image, row, bands, full, sides): boxes
        whose value depends on where the box begins and ends (their range is
        wide and more than ``TOP_BOTTOM_TIMES`` the sides-only range; the
        largest of each range is given); ``"unboxed_band"`` (image, row, side):
        something that looks like a band beside a row, without a box.
        """
        notes: list[tuple[str, dict[str, Any]]] = []
        rows = self.rows()
        by_key = {row.key: row for row in rows}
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
            empty = row.empty_bands
            if empty:
                notes.append(("no_band", {
                    "image": row.image_name,
                    "row": row.row_number,
                    "bands": ", ".join(empty),
                }))
            # Named once: a box without a band is not named again for
            # measuring no more than empty membrane.
            below = [band for band in row.blank_bands if band not in set(empty)]
            if below:
                notes.append(("below_blank", {
                    "image": row.image_name,
                    "row": row.row_number,
                    "bands": ", ".join(below),
                }))
            faint = [band for band in row.caution_bands if band not in set(empty)]
            if faint:
                notes.append(("blank_caution", {
                    "image": row.image_name,
                    "row": row.row_number,
                    "bands": ", ".join(faint),
                }))
            cut = row.cut_bands
            if cut:
                notes.append(("cut_band", {
                    "image": row.image_name,
                    "row": row.row_number,
                    "bands": ", ".join(cut),
                }))
            wide = row.wide_bands
            if wide:
                notes.append(("wide_band", {
                    "image": row.image_name,
                    "row": row.row_number,
                    "bands": ", ".join(wide),
                }))
            # A box named for two close bands inside it is not named again for
            # a second band beside it: one notice for one thing.
            together = set(row.joined_bands)
            double = [band for band in row.double_bands if band not in together]
            if double:
                notes.append(("second_band", {
                    "image": row.image_name,
                    "row": row.row_number,
                    "bands": ", ".join(double),
                }))
            joined = row.joined_bands
            if joined:
                notes.append(("joined_bands", {
                    "image": row.image_name,
                    "row": row.row_number,
                    "bands": ", ".join(joined),
                }))
            sloped = row.sloped_bands
            if sloped:
                notes.append(("on_slope", {
                    "image": row.image_name,
                    "row": row.row_number,
                    "bands": ", ".join(name for name, _full, _sides in sloped),
                    "full": max(full for _name, full, _sides in sloped),
                    "sides": max(sides for _name, _full, sides in sloped),
                }))
            low = row.low_boxes
            if low:
                notes.append(("low_box", {
                    "image": row.image_name,
                    "row": row.row_number,
                    "bands": ", ".join(name for name, _full, _sides in low),
                    "full": max(full for _name, full, _sides in low),
                    "sides": max(sides for _name, _full, sides in low),
                }))
            unsteady = row.unsteady_bands
            if unsteady:
                notes.append(("wide_range", {
                    "image": row.image_name,
                    "row": row.row_number,
                    "bands": ", ".join(unsteady),
                }))
        for row in rows:
            if row.role == ROLE_IGNORE:
                continue
            entry = self._images.get(row.image_key)
            for note in (entry.unboxed if entry else []):
                if int(note.get("row", 0)) == row.row_number:
                    notes.append(("unboxed_band", {
                        "image": row.image_name,
                        "row": row.row_number,
                        "side": str(note.get("side", "right")),
                    }))
        proteins = self._proteins_of(rows)
        for target in proteins.values():
            if target.role != ROLE_TARGET:
                continue
            divided = self._reference_of(target, proteins) is not None
            for row in target.rows:
                details: dict[str, Any] = {"replicate": row.replicate}
                if target.name:
                    details["protein"] = target.name
                partner = by_key.get(row.divided_by) if row.divided_by else None
                if partner is None:
                    if divided:
                        missing: dict[str, Any] = {"image": row.image_name, "row": row.row_number}
                        if target.name:
                            missing["protein"] = target.name
                        notes.append(("no_partner", missing))
                    continue
                unusable = partner.unusable_lanes(self.metric)
                entry = ("no_ratio", {
                    "image": partner.image_name,
                    "row": partner.row_number,
                    "lanes": lane_ranges(unusable),
                })
                if unusable and entry not in notes:
                    notes.append(entry)
                if row.lane_count != partner.lane_count:
                    notes.append(("lane_mismatch", dict(details)))
                if row.image_key != partner.image_key:
                    notes.append(("separate_images", dict(details)))
        return notes

    # ── Export ────────────────────────────────────────────────────────────────

    def records(self, only: set[tuple[str, int]] | None = None) -> list[dict[str, Any]]:
        """One flat record per measured box, traceable back to its image.

        With ``only``, the boxes of these rows (``BandRow.key``) alone.
        """
        out: list[dict[str, Any]] = []
        role_names = {ROLE_TARGET: "Target", ROLE_LOADING: "Loading control", ROLE_IGNORE: "Ignored"}
        rows = self.rows()
        by_key = {row.key: row for row in rows}
        divided_by: dict[tuple[str, int], str] = {}
        for row in rows:
            partner = by_key.get(row.divided_by) if row.divided_by else None
            if partner is not None:
                where = f"row {partner.row_number}"
                if partner.image_key != row.image_key:
                    where += f" of {partner.image_name}"
                divided_by[row.key] = f"{partner.name} ({where})" if partner.name else where.capitalize()
        for row in rows:
            if only is not None and row.key not in only:
                continue
            for index, m in enumerate(row.measurements, start=1):
                out.append({
                    "Image": row.image_name,
                    "Row": row.row_number,
                    "Protein": row.name,
                    "Role": role_names[row.role],
                    "Divided by": divided_by.get(row.key, ""),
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
                    "Background from": m.get("Background from") or "",
                    "Baseline first row": (m.get("Baseline rows") or (None, None))[0],
                    "Baseline last row": (m.get("Baseline rows") or (None, None))[1],
                    # First and last row of that box (its bottom edge less one).
                    "Baseline found on box": (
                        "rows {:g} to {:g}".format(m["Baseline box"][0], m["Baseline box"][1] - 1)
                        if m.get("Baseline box") else ""
                    ),
                    "Band intensity (net volume)": m.get("Net IntDen"),
                    "Band intensity low": m.get("Net low"),
                    "Band intensity high": m.get("Net high"),
                    "Band intensity range (±%)": net_range_percent(m),
                    "Band intensity low (sides only)": m.get("Net side low"),
                    "Band intensity high (sides only)": m.get("Net side high"),
                    "Band intensity range, sides only (±%)": net_range_percent(
                        m, "Net side low", "Net side high"
                    ),
                    OTHER_METHOD_COLUMN[self.background_method]: m.get("Net other"),
                    "Blank": m.get("Blank tier") or m.get("Blank note") or "",
                    "Blank limit (95th percentile)": m.get("Blank limit"),
                    "Blank median": m.get("Blank median"),
                    "Blank boxes": m.get("Blank boxes"),
                    "Saturated pixels": m.get("Saturated"),
                    "Band seen": "" if m.get("band_seen") is None else (
                        "yes" if m.get("band_seen") else "no"
                    ),
                    "Box cuts band": "" if m.get("Cuts band") is None else (
                        "yes" if m.get("Cuts band") else "no"
                    ),
                    "Band wider than box": "" if m.get("Band wider") is None else (
                        "yes" if any(m.get("Band wider")) else "no"
                    ),
                    "Second band": "" if m.get("second_band") is None else (
                        "yes" if m.get("second_band") else "no"
                    ),
                    "Two bands in box": "" if m.get("Joined bands") is None else (
                        "yes" if m.get("Joined bands") else "no"
                    ),
                })
        return out
