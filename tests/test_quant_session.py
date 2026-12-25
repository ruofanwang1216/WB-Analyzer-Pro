"""Band rows of a session: roles, replicate numbers, the data table and cautions."""
from __future__ import annotations

import unittest

from core.quant_session import (
    METRIC_MEAN, METRIC_RAW, REFERENCE_NONE, ROLE_IGNORE, ROLE_LOADING, ROLE_TARGET, QuantSession,
    lane_ranges, protein_id,
)


def _row(values: list[float], *, raw_extra: float = 100.0, saturated: dict[int, int] | None = None) -> list[dict]:
    saturated = saturated or {}
    return [
        {
            "lane": lane,
            "Area": 50,
            "Mean": (value + raw_extra) / 50,
            "IntDen": value + raw_extra,
            "Net IntDen": value,
            "Background": raw_extra / 50,
            "Saturated": saturated.get(lane, 0),
            "box_x": 10 * lane, "box_y": 5, "box_width": 10, "box_height": 5,
        }
        for lane, value in enumerate(values, start=1)
    ]


class QuantSessionTests(unittest.TestCase):
    def test_two_rows_on_one_blot_are_target_then_loading(self) -> None:
        session = QuantSession()
        session.set_image_rows("a.tif", "a.tif", [_row([10, 20, 30]), _row([5, 5, 5])])

        rows = session.rows()

        self.assertEqual([(r.role, r.replicate) for r in rows], [(ROLE_TARGET, 1), (ROLE_LOADING, 1)])
        self.assertEqual(session.table(), {
            "lanes": 3, "replicates": 1,
            "target": [[10.0, 20.0, 30.0]], "loading": [[5.0, 5.0, 5.0]],
            "below_blank": [[False, False, False]],
        })

    def test_target_image_followed_by_loading_image_pairs_up(self) -> None:
        session = QuantSession()
        session.set_image_rows("target.tif", "target.tif", [_row([10, 20])], order=0)
        session.set_image_rows("loading.tif", "loading.tif", [_row([4, 4])], order=1)
        session.set_image_rows("target2.tif", "target2.tif", [_row([12, 22])], order=2)
        session.set_image_rows("loading2.tif", "loading2.tif", [_row([4, 5])], order=3)

        table = session.table()

        self.assertEqual(table["replicates"], 2)
        self.assertEqual(table["target"], [[10.0, 20.0], [12.0, 22.0]])
        self.assertEqual(table["loading"], [[4.0, 4.0], [4.0, 5.0]])

    def test_chosen_role_wins_and_later_rows_follow_from_it(self) -> None:
        session = QuantSession()
        session.set_image_rows("a.tif", "a.tif", [_row([1, 1]), _row([2, 2]), _row([3, 3])])
        session.set_role("a.tif", 1, ROLE_IGNORE)

        rows = session.rows()

        self.assertEqual(
            [(r.role, r.replicate) for r in rows],
            [(ROLE_IGNORE, None), (ROLE_TARGET, 1), (ROLE_LOADING, 1)],
        )
        self.assertEqual(session.table()["target"], [[2.0, 2.0]])
        with self.assertRaises(ValueError):
            session.set_role("a.tif", 1, "something else")

    def test_groups_side_by_side_share_a_role_and_count_as_replicates(self) -> None:
        def group(values, x, y):
            rows = _row(values)
            for lane, m in enumerate(rows):
                m.update(box_x=x + 10 * lane, box_y=y)
            return rows

        session = QuantSession()
        # Two groups of three lanes on the upper line, two on the lower line.
        session.set_image_rows("a.tif", "a.tif", [
            group([10, 20, 30], 10, 5), group([11, 21, 31], 100, 6),
            group([5, 5, 5], 10, 60), group([6, 6, 6], 100, 61),
        ])

        rows = session.rows()
        self.assertEqual(
            [(r.role, r.replicate) for r in rows],
            [(ROLE_TARGET, 1), (ROLE_TARGET, 2), (ROLE_LOADING, 1), (ROLE_LOADING, 2)],
        )
        self.assertEqual(session.table(), {
            "lanes": 3, "replicates": 2,
            "target": [[10.0, 20.0, 30.0], [11.0, 21.0, 31.0]],
            "loading": [[5.0, 5.0, 5.0], [6.0, 6.0, 6.0]],
            "below_blank": [[False, False, False], [False, False, False]],
        })

        # The second group can still be given another job: a loading control.
        session.set_role("a.tif", 2, ROLE_LOADING)
        self.assertEqual(
            [(r.role, r.replicate) for r in session.rows()[:2]],
            [(ROLE_TARGET, 1), (ROLE_LOADING, 1)],
        )

    def test_missing_partner_leaves_that_table_row_empty(self) -> None:
        session = QuantSession()
        session.set_image_rows("a.tif", "a.tif", [_row([1, 2, 3])])

        table = session.table()

        self.assertEqual(table["target"], [[1.0, 2.0, 3.0]])
        self.assertEqual(table["loading"], [None])

    def test_box_values_follow_the_rows_of_the_table(self) -> None:
        session = QuantSession()
        dark = _row([4, 5, 6])
        for box in dark:
            box["light_on_dark"] = False
        session.set_image_rows("a.tif", "a.tif", [_row([10, 20, 30]), _row([5, 5, 5])])

        values = session.box_values()
        means = values["box_values"]

        # One line per replicate of table(): the Mean of every target box.
        self.assertEqual(means["mean"], [[2.2, 2.4, 2.6]])
        self.assertFalse(values["dark_bands"])

        # A second target row, on an image with dark bands; a missing box has no mean.
        session.set_image_rows("b.tif", "b.tif", [dark[:2]])
        values = session.box_values()
        means = values["box_values"]
        self.assertEqual(means["mean"], [[2.2, 2.4, 2.6], [2.08, 2.1, None]])
        self.assertTrue(values["dark_bands"])
        self.assertEqual(len(session.table()["target"]), len(means["mean"]))

    def test_net_volume_is_the_default_and_raw_is_a_choice(self) -> None:
        session = QuantSession()
        session.set_image_rows("a.tif", "a.tif", [_row([10, 20], raw_extra=100)])

        self.assertEqual(session.table()["target"], [[10.0, 20.0]])
        session.metric = METRIC_RAW
        self.assertEqual(session.table()["target"], [[110.0, 120.0]])

    def test_the_table_can_show_the_mean_of_the_boxes(self) -> None:
        session = QuantSession()
        session.set_image_rows("a.tif", "a.tif", [_row([10, 20], raw_extra=100), _row([5, 5])])
        session.set_role("a.tif", 2, ROLE_LOADING)
        every = session.box_values()["box_values"]
        self.assertEqual(every["net"], [[10.0, 20.0]])
        self.assertEqual(every["raw"], [[110.0, 120.0]])

        session.metric = METRIC_MEAN

        # Target and loading rows alike; the other values stay at hand for the chart.
        self.assertEqual(session.table()["target"], every["mean"])
        self.assertEqual(
            session.table()["loading"],
            [[box["Mean"] for box in session.rows()[1].measurements]],
        )
        self.assertEqual(session.box_values()["box_values"], every)

        # Kept in the experiment file.
        other = QuantSession()
        other.import_state(session.export_state())
        self.assertEqual(other.metric, METRIC_MEAN)

    def test_deleted_box_leaves_a_gap_instead_of_shifting_lanes(self) -> None:
        session = QuantSession()
        row = [m for m in _row([10, 20, 30]) if m["lane"] != 2]
        session.set_image_rows("a.tif", "a.tif", [row])

        self.assertEqual(session.table()["target"], [[10.0, None, 30.0]])

    def test_saturated_lanes_and_lane_mismatch_are_reported(self) -> None:
        session = QuantSession()
        session.set_image_rows(
            "a.tif", "blot A", [_row([1, 2, 3, 4], saturated={2: 7, 3: 1, 4: 2}), _row([5, 5, 5])]
        )

        warnings = session.warnings()

        self.assertIn(("saturated", {"image": "blot A", "row": 1, "lanes": "2–4"}), warnings)
        self.assertIn(("lane_mismatch", {"replicate": 1}), warnings)
        session.set_role("a.tif", 1, ROLE_IGNORE)
        self.assertFalse([w for w in session.warnings() if w[0] == "saturated"])

    def test_records_trace_every_box_back_to_its_image(self) -> None:
        session = QuantSession()
        session.set_image_rows("/x/a.tif", "a.tif", [_row([10, 20]), _row([5, 6])])
        session.set_name("/x/a.tif", 1, " pERK ")

        records = session.records()

        self.assertEqual(len(records), 4)
        first = records[0]
        self.assertEqual(first["Image"], "a.tif")
        self.assertEqual((first["Row"], first["Protein"], first["Role"], first["Replicate"], first["Lane"]),
                         (1, "pERK", "Target", 1, 1))
        self.assertEqual((first["Box x"], first["Box y"], first["Box width"], first["Box height"]), (10, 5, 10, 5))
        self.assertEqual(first["Net volume (Net IntDen)"], 10)
        self.assertEqual(first["Raw volume (IntDen)"], 110)
        self.assertEqual(records[2]["Role"], "Loading control")

    def test_removed_rows_and_images_take_their_choices_with_them(self) -> None:
        session = QuantSession()
        session.set_image_rows("a.tif", "a.tif", [_row([1]), _row([2])])
        session.set_role("a.tif", 2, ROLE_TARGET)
        session.set_name("a.tif", 2, "Akt")

        session.set_image_rows("a.tif", "a.tif", [_row([1])])
        session.set_image_rows("a.tif", "a.tif", [_row([1]), _row([2])])

        second = session.rows()[1]
        self.assertEqual((second.role, second.name), (ROLE_LOADING, ""))
        session.remove_image("a.tif")
        self.assertFalse(session.has_rows())
        self.assertEqual(session.table()["replicates"], 0)

    def test_deleting_a_row_keeps_the_roles_and_names_of_the_rows_after_it(self) -> None:
        session = QuantSession()
        session.set_image_rows("a.tif", "a.tif", [_row([1]), _row([2]), _row([3])], order=0)
        session.set_image_rows("b.tif", "b.tif", [_row([4])], order=1)
        session.set_name("a.tif", 2, "GAPDH")
        session.set_name("a.tif", 3, "pAkt")
        before = [(row.key, row.role) for row in session.rows()]
        self.assertEqual([role for _key, role in before],
                         [ROLE_TARGET, ROLE_LOADING, ROLE_TARGET, ROLE_LOADING])

        self.assertTrue(session.remove_row("a.tif", 1))

        rows = session.rows()
        self.assertEqual(
            [(row.key, row.role, row.name) for row in rows],
            [(("a.tif", 1), ROLE_LOADING, "GAPDH"), (("a.tif", 2), ROLE_TARGET, "pAkt"),
             (("b.tif", 1), ROLE_LOADING, "")],
        )
        self.assertEqual([row.measurements[0]["Net IntDen"] for row in rows], [2, 3, 4])
        self.assertFalse(session.remove_row("a.tif", 9))
        self.assertFalse(session.remove_row("missing.tif", 1))

    @staticmethod
    def _at(y: float, values: list[float], x: float = 0.0) -> list[dict]:
        """A row of boxes at height ``y`` on the image (and ``x`` to the right)."""
        return [dict(m, box_y=y, box_x=m["box_x"] + x) for m in _row(values)]

    def test_a_row_added_above_takes_the_role_that_is_missing(self) -> None:
        # The target protein sits under the loading control and is boxed first.
        session = QuantSession()
        session.set_image_rows("a.tif", "a.tif", [self._at(200, [10, 20, 30])])
        session.set_name("a.tif", 1, "pERK")
        self.assertEqual([row.role for row in session.rows()], [ROLE_TARGET])

        # Then the loading control above it: rows are numbered from the top,
        # so the target becomes row 2, and it is still the target.
        session.set_image_rows(
            "a.tif", "a.tif", [self._at(50, [5, 5, 5]), self._at(200, [10, 20, 30])]
        )

        rows = session.rows()
        self.assertEqual(
            [(row.row_number, row.role, row.name) for row in rows],
            [(1, ROLE_LOADING, ""), (2, ROLE_TARGET, "pERK")],
        )
        self.assertEqual(session.table()["target"], [[10.0, 20.0, 30.0]])
        self.assertEqual(session.table()["loading"], [[5.0, 5.0, 5.0]])

    def test_roles_picked_by_hand_stay_when_rows_are_boxed_again(self) -> None:
        session = QuantSession()
        top, bottom = self._at(50, [5, 5, 5]), self._at(200, [10, 20, 30])
        session.set_image_rows("a.tif", "a.tif", [top, bottom])
        session.set_role("a.tif", 1, ROLE_LOADING)
        session.set_role("a.tif", 2, ROLE_TARGET)

        # Boxing the top row again, a little differently, or a third row in
        # between, leaves both choices as they are.
        session.set_image_rows("a.tif", "a.tif", [self._at(52, [6, 6, 6]), bottom])
        self.assertEqual([row.role for row in session.rows()], [ROLE_LOADING, ROLE_TARGET])

        session.set_image_rows(
            "a.tif", "a.tif", [self._at(52, [6, 6, 6]), self._at(120, [1, 1, 1]), bottom]
        )
        self.assertEqual(
            [row.role for row in session.rows()], [ROLE_LOADING, ROLE_TARGET, ROLE_TARGET]
        )
        self.assertEqual(session.rows()[2].measurements[0]["Net IntDen"], 10)

    def test_a_group_added_beside_a_row_takes_that_rows_role(self) -> None:
        session = QuantSession()
        session.set_image_rows("a.tif", "a.tif", [self._at(200, [1, 2, 3], x=100)])
        session.set_role("a.tif", 1, ROLE_LOADING)

        session.set_image_rows(
            "a.tif", "a.tif", [self._at(200, [4, 5, 6]), self._at(200, [1, 2, 3], x=100)]
        )

        self.assertEqual(
            [(row.role, row.replicate) for row in session.rows()],
            [(ROLE_LOADING, 1), (ROLE_LOADING, 2)],
        )

    def test_a_fresh_detection_starts_the_roles_again(self) -> None:
        session = QuantSession()
        session.set_image_rows("a.tif", "a.tif", [self._at(200, [1, 2, 3])])
        session.set_image_rows("a.tif", "a.tif", [])

        session.set_image_rows(
            "a.tif", "a.tif", [self._at(50, [5, 5, 5]), self._at(200, [1, 2, 3])]
        )

        self.assertEqual([row.role for row in session.rows()], [ROLE_TARGET, ROLE_LOADING])

    def test_a_row_knows_the_numbers_of_its_boxes_on_the_image(self) -> None:
        def numbered(first: int, count: int) -> list[dict]:
            return [dict(m, band=f"#{first + i}") for i, m in enumerate(_row([1.0] * count))]

        session = QuantSession()
        session.set_image_rows(
            "a.tif", "a.tif", [numbered(1, 9), numbered(10, 9), numbered(19, 1), _row([1])]
        )

        rows = session.rows()
        self.assertEqual(rows[1].band_numbers, list(range(10, 19)))
        self.assertEqual(
            [row.band_span for row in rows], ["#1–#9", "#10–#18", "#19", ""]
        )

    def test_lane_ranges_are_compact(self) -> None:
        self.assertEqual(lane_ranges([1, 2, 3, 5]), "1–3, 5")
        self.assertEqual(lane_ranges([6]), "6")
        self.assertEqual(lane_ranges([]), "")
        self.assertEqual(lane_ranges([4, 1, 2, 2]), "1–2, 4")


def _stacked(values: list[float], y: float) -> list[dict]:
    """A row of boxes at height ``y``: rows at different heights are different proteins."""
    row = _row(values)
    for m in row:
        m["box_y"] = y
    return row


class ProteinTests(unittest.TestCase):
    """Rows named after their protein: replicates, and what a target is divided by."""

    def _three_proteins(self) -> QuantSession:
        session = QuantSession()
        session.set_image_rows("a.tif", "a.tif", [
            _stacked([10, 20, 30], 10), _stacked([8, 8, 8], 60), _stacked([4, 4, 4], 110),
        ])
        session.set_role("a.tif", 1, ROLE_TARGET)
        session.set_role("a.tif", 2, ROLE_TARGET)
        session.set_role("a.tif", 3, ROLE_LOADING)
        session.set_name("a.tif", 1, "pERK")
        session.set_name("a.tif", 2, "ERK")
        session.set_name("a.tif", 3, "Vinculin")
        return session

    def test_two_targets_share_the_one_loading_control_of_their_blot(self) -> None:
        session = self._three_proteins()

        rows = session.rows()

        self.assertEqual([(r.name, r.role, r.replicate) for r in rows], [
            ("pERK", ROLE_TARGET, 1), ("ERK", ROLE_TARGET, 1), ("Vinculin", ROLE_LOADING, 1),
        ])
        self.assertEqual([r.divided_by for r in rows], [("a.tif", 3), ("a.tif", 3), None])
        self.assertEqual(
            [protein.name for protein in session.proteins(ROLE_TARGET)], ["pERK", "ERK"]
        )
        self.assertEqual(session.table(protein_id(ROLE_TARGET, "pERK")), {
            "lanes": 3, "replicates": 1,
            "target": [[10.0, 20.0, 30.0]], "loading": [[4.0, 4.0, 4.0]],
            "below_blank": [[False, False, False]],
        })
        self.assertEqual(session.table(protein_id(ROLE_TARGET, "ERK")), {
            "lanes": 3, "replicates": 1,
            "target": [[8.0, 8.0, 8.0]], "loading": [[4.0, 4.0, 4.0]],
            "below_blank": [[False, False, False]],
        })
        self.assertEqual(session.warnings(), [])

    def test_a_target_can_be_divided_by_another_target_or_by_nothing(self) -> None:
        session = self._three_proteins()
        perk, erk = protein_id(ROLE_TARGET, "pERK"), protein_id(ROLE_TARGET, "ERK")

        session.set_reference(perk, erk)

        self.assertEqual(session.table(perk)["loading"], [[8.0, 8.0, 8.0]])
        self.assertEqual(session.describe(perk)["reference_name"], "ERK")
        self.assertEqual(session.table(erk)["loading"], [[4.0, 4.0, 4.0]])   # ERK is unchanged
        self.assertEqual(
            [p.name for p in session.reference_choices(perk)], ["Vinculin", "ERK"]
        )

        session.set_reference(perk, REFERENCE_NONE)
        self.assertEqual(session.table(perk)["loading"], [None])
        self.assertIsNone(session.describe(perk)["reference"])
        self.assertEqual(session.warnings(), [])   # not divided on purpose: nothing is missing

        session.set_reference(perk, None)
        self.assertEqual(session.describe(perk)["reference_name"], "Vinculin")

    def test_a_target_row_alone_is_not_divided_and_has_nothing_to_choose_from(self) -> None:
        session = QuantSession()
        session.set_image_rows("a.tif", "a.tif", [_row([10, 20, 30])])

        alone = session.describe()

        # One target row and nothing else: shown as measured, and nothing is missing.
        self.assertIsNone(alone["reference"])
        self.assertFalse(alone["divided"])
        self.assertFalse(alone["unnormalized"])          # not a choice of the user
        self.assertEqual(alone["choices"], [])
        self.assertEqual(session.table()["target"], [[10.0, 20.0, 30.0]])
        self.assertEqual(session.table()["loading"], [None])
        self.assertEqual(session.warnings(), [])

    def test_describe_says_what_a_target_is_divided_by_and_what_it_can_be(self) -> None:
        session = QuantSession()
        session.set_image_rows("a.tif", "a.tif", [_row([10, 20, 30]), _row([5, 5, 5])])
        loading = protein_id(ROLE_LOADING, "")

        paired = session.describe()

        self.assertEqual(paired["reference"], loading)
        self.assertTrue(paired["divided"])
        self.assertEqual(paired["choices"], [(loading, ROLE_LOADING, "")])

        # "Divide by: Nothing": not divided by choice, and the loading control stays on offer.
        session.set_reference(paired["id"], REFERENCE_NONE)
        chosen = session.describe()
        self.assertFalse(chosen["divided"])
        self.assertTrue(chosen["unnormalized"])
        self.assertEqual(chosen["choices"], [(loading, ROLE_LOADING, "")])
        self.assertEqual(session.table()["loading"], [None])

        session.set_reference(paired["id"], loading)
        self.assertTrue(session.describe()["divided"])
        self.assertEqual(session.table()["loading"], [[5.0, 5.0, 5.0]])

    def test_describe_without_a_target_offers_nothing(self) -> None:
        session = QuantSession()
        session.set_image_rows("a.tif", "a.tif", [_row([10, 20, 30])])
        session.set_role("a.tif", 1, ROLE_LOADING)

        described = session.describe()

        self.assertIsNone(described["id"])
        self.assertEqual(described["choices"], [])

    def test_rows_with_one_name_are_replicates_each_with_its_own_blot(self) -> None:
        session = QuantSession()
        for order, (name, target, loading) in enumerate(
            [("a.tif", [10, 20], [5, 5]), ("b.tif", [12, 22], [6, 6])]
        ):
            session.set_image_rows(name, name, [_stacked(target, 10), _stacked(loading, 60)], order=order)
            session.set_name(name, 1, "pERK" if order == 0 else " perk ")
            session.set_name(name, 2, "Vinculin")

        rows = session.rows()

        self.assertEqual([(r.role, r.replicate) for r in rows], [
            (ROLE_TARGET, 1), (ROLE_LOADING, 1), (ROLE_TARGET, 2), (ROLE_LOADING, 2),
        ])
        self.assertEqual(rows[2].divided_by, ("b.tif", 2))
        self.assertEqual(len(session.proteins(ROLE_TARGET)), 1)
        self.assertEqual(session.table()["target"], [[10.0, 20.0], [12.0, 22.0]])
        self.assertEqual(session.table()["loading"], [[5.0, 5.0], [6.0, 6.0]])

    def test_a_second_target_without_a_name_has_nothing_to_divide_it_by(self) -> None:
        session = QuantSession()
        session.set_image_rows("a.tif", "blot A", [
            _stacked([10, 20], 10), _stacked([8, 8], 60), _stacked([4, 4], 110),
        ])
        session.set_role("a.tif", 2, ROLE_TARGET)
        session.set_role("a.tif", 3, ROLE_LOADING)

        # Without names the two targets are replicates of one protein.
        self.assertEqual([r.replicate for r in session.rows()], [1, 2, 1])
        self.assertIn(("no_partner", {"image": "blot A", "row": 2}), session.warnings())

        session.set_name("a.tif", 2, "ERK")
        self.assertEqual([r.replicate for r in session.rows()], [1, 1, 1])
        self.assertEqual(session.warnings(), [])

    def test_target_and_loading_control_on_different_images_are_reported(self) -> None:
        session = QuantSession()
        session.set_image_rows("target.tif", "target.tif", [_row([10, 20])], order=0)
        session.set_image_rows("loading.tif", "loading.tif", [_row([4, 4])], order=1)

        self.assertEqual(session.rows()[0].divided_by, ("loading.tif", 1))
        self.assertIn(("separate_images", {"replicate": 1}), session.warnings())

    def test_renaming_a_protein_keeps_what_it_is_divided_by(self) -> None:
        session = self._three_proteins()
        session.set_reference(protein_id(ROLE_TARGET, "pERK"), protein_id(ROLE_TARGET, "ERK"))

        session.set_name("a.tif", 1, "p-ERK1/2")
        session.set_name("a.tif", 2, "total ERK")

        described = session.describe(protein_id(ROLE_TARGET, "p-ERK1/2"))
        self.assertEqual(described["reference_name"], "total ERK")

    def test_records_say_what_each_row_was_divided_by(self) -> None:
        session = self._three_proteins()

        records = session.records()

        self.assertEqual(records[0]["Protein"], "pERK")
        self.assertEqual(records[0]["Divided by"], "Vinculin (row 3)")
        self.assertEqual(records[-1]["Divided by"], "")


if __name__ == "__main__":
    unittest.main()
