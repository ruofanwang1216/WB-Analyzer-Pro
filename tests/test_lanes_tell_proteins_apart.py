"""Unnamed band rows with different numbers of lanes are different proteins.

Skye, Dec 31 2026: a pair of blots with three lanes and a pair with nine were
open together; the Data table made them replicate 1 and 2 of one protein.
"""
from __future__ import annotations

from core.quant_session import ROLE_LOADING, ROLE_TARGET, QuantSession


def _row(lanes: int, value: float = 100.0) -> list[dict]:
    return [
        {"lane": lane, "Net IntDen": value * lane, "IntDen": value * lane, "Area": 10,
         "box_x": 10.0 * lane, "box_y": 5.0, "box_width": 8.0, "box_height": 4.0}
        for lane in range(1, lanes + 1)
    ]


def _session(*blots: tuple[str, int, str]) -> QuantSession:
    session = QuantSession()
    for name, lanes, role in blots:
        session.set_image_rows(name, name, [_row(lanes)])
        session.set_role(name, 1, role)
    return session


def test_two_pairs_of_blots_with_three_and_nine_lanes_are_two_densitometries():
    session = _session(
        ("me2 1208", 3, ROLE_TARGET), ("total 1208", 3, ROLE_LOADING),
        ("me2 1209", 9, ROLE_TARGET), ("total 1209", 9, ROLE_LOADING),
    )
    targets = session.proteins(ROLE_TARGET)

    assert [len(protein.rows) for protein in targets] == [1, 1]
    assert len({protein.id for protein in targets}) == 2
    first, second = (session.table(protein.id) for protein in targets)
    assert (first["lanes"], first["replicates"]) == (3, 1)
    assert (second["lanes"], second["replicates"]) == (9, 1)
    # Each is divided by the loading blot with as many lanes.
    pairs = [session.table_rows(protein.id)[0] for protein in targets]
    assert [(t.image_key, o.image_key) for t, o in pairs] == [
        ("me2 1208", "total 1208"), ("me2 1209", "total 1209"),
    ]
    assert [row.replicate for row in session.rows()] == [1, 1, 1, 1]


def test_blots_with_the_same_number_of_lanes_are_still_replicates():
    session = _session(
        ("a", 6, ROLE_TARGET), ("a loading", 6, ROLE_LOADING),
        ("b", 6, ROLE_TARGET), ("b loading", 6, ROLE_LOADING),
    )
    (target,) = session.proteins(ROLE_TARGET)
    assert [row.replicate for row in target.rows] == [1, 2]
    assert target.id == "target:"


def test_a_typed_name_says_which_rows_belong_together_whatever_their_lanes():
    session = _session(("a", 3, ROLE_TARGET), ("b", 9, ROLE_TARGET))
    assert len(session.proteins(ROLE_TARGET)) == 2
    session.set_name("a", 1, "pERK")
    session.set_name("b", 1, "pERK")
    (target,) = session.proteins(ROLE_TARGET)
    assert [row.replicate for row in target.rows] == [1, 2]


def test_one_lane_without_a_box_does_not_make_another_protein():
    session = _session(("a", 6, ROLE_TARGET), ("b", 5, ROLE_TARGET))
    (target,) = session.proteins(ROLE_TARGET)
    assert [row.replicate for row in target.rows] == [1, 2]
