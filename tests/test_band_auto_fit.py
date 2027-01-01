import unittest

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from PySide6.QtCore import QRectF

from core.band_auto_fit import aspect_fit_placement, calculate_band_auto_fit
from core.figure_project import ImageBBox
from core.lane_auto_detect import band_spans_in_boxes


def _lane(index: int, x: float, band_y: float, band_h: float = 10.0) -> dict:
    return {
        "lane_index": index,
        "lane_rect": QRectF(x, 20.0, 20.0, 60.0),
        "bands": [
            {
                "band_index": 1,
                "row_index": 1,
                "band_rect": QRectF(x, band_y, 20.0, band_h),
            }
        ],
    }


class BandAutoFitTests(unittest.TestCase):
    def test_aspect_fit_uses_one_scale_and_centers(self) -> None:
        placement = aspect_fit_placement(200, 100, 100, 100)
        self.assertAlmostEqual(placement.scale, 0.5)
        self.assertAlmostEqual(placement.width, 100)
        self.assertAlmostEqual(placement.height, 50)
        self.assertAlmostEqual(placement.x, 0)
        self.assertAlmostEqual(placement.y, 25)
        self.assertAlmostEqual(placement.width / placement.height, 2.0)

    def test_multi_lane_crop_preserves_one_strip_and_margins(self) -> None:
        result = calculate_band_auto_fit(
            [_lane(1, 20, 42), _lane(2, 50, 44), _lane(3, 80, 43)],
            search_roi=QRectF(10, 10, 110, 90),
            image_width=150,
            image_height=120,
            horizontal_margin_px=5,
            vertical_margin_px=6,
            expected_lane_count=3,
        )
        self.assertEqual(result.lane_count, 3)
        self.assertEqual(result.band_count, 3)
        self.assertAlmostEqual(result.crop_box.x, 15)
        self.assertAlmostEqual(result.crop_box.w, 90)
        self.assertLessEqual(result.crop_box.y, 36)
        self.assertGreaterEqual(result.crop_box.y + result.crop_box.h, 60)
        self.assertFalse(result.low_confidence)

    def test_crop_clamps_to_search_and_reports_margin_clipping(self) -> None:
        result = calculate_band_auto_fit(
            [_lane(1, 0, 1)],
            search_roi=QRectF(0, 0, 30, 30),
            image_width=30,
            image_height=30,
            horizontal_margin_px=20,
            vertical_margin_px=20,
            expected_lane_count=1,
        )
        self.assertEqual(result.crop_box.x, 0)
        self.assertEqual(result.crop_box.y, 0)
        self.assertLessEqual(result.crop_box.x + result.crop_box.w, 30)
        self.assertLessEqual(result.crop_box.y + result.crop_box.h, 30)
        self.assertTrue(result.margin_clipped)

    def test_the_strip_stays_inside_the_region_as_drawn(self) -> None:
        # Boxes of a drawn region fill it and the last one reaches past it:
        # the strip used to run 2 px margin + the overhang past the region
        # and showed a piece of the band of the next lane.
        lanes = [_lane(1, 40, 42), _lane(2, 60, 42), _lane(3, 80, 42)]
        lanes[2]["bands"][0]["band_rect"] = QRectF(80, 42, 24, 10)
        result = calculate_band_auto_fit(
            lanes,
            search_roi=QRectF(40, 30, 60, 34),
            image_width=300,
            image_height=120,
            horizontal_margin_px=2,
            vertical_margin_px=2,
            expected_lane_count=3,
        )
        crop = result.crop_box
        self.assertAlmostEqual(crop.x, 40)
        self.assertAlmostEqual(crop.x + crop.w, 100)
        self.assertAlmostEqual(crop.y, 40)
        self.assertAlmostEqual(crop.y + crop.h, 54)
        # Stopping at the region is not the image boundary: no message.
        self.assertFalse(result.margin_clipped)

    def test_the_strip_follows_a_region_pulled_in(self) -> None:
        lanes = [_lane(1, 40, 42), _lane(2, 60, 42), _lane(3, 80, 42)]

        def crop_for(region: QRectF):
            return calculate_band_auto_fit(
                lanes,
                search_roi=region,
                image_width=300,
                image_height=120,
                expected_lane_count=3,
            ).crop_box

        wide = crop_for(QRectF(30, 30, 80, 34))
        self.assertAlmostEqual(wide.x, 38)
        self.assertAlmostEqual(wide.x + wide.w, 102)
        pulled_in = crop_for(QRectF(30, 30, 66, 34))
        self.assertAlmostEqual(pulled_in.x, 38)
        self.assertAlmostEqual(pulled_in.x + pulled_in.w, 96)
        lower = crop_for(QRectF(30, 45, 80, 34))
        self.assertAlmostEqual(lower.y, 45)

    def test_three_lanes_of_a_nine_lane_row_show_no_band_beside_them(self) -> None:
        from scipy.ndimage import gaussian_filter
        from core.blot_auto_detect import image_light_on_dark
        from core.lane_auto_detect import detect_lanes_in_roi

        rng = np.random.default_rng(0)
        image = np.full((300, 530), 60000.0)
        signal = np.zeros_like(image)
        for lane in range(9):
            left = 40 + lane * 50 + 5
            signal[146:154, left:left + 40] = 30000 * (0.6 + 0.4 * rng.random())
        image = image - gaussian_filter(signal, (1.5, 2.5)) + rng.normal(0, 150, image.shape)
        pixels = np.clip(image, 0, 65535).astype(np.uint16)
        for group in range(3):
            for narrower in (0, 3, 6):
                region = (42.0 + group * 150, 130.0, 146.0 - narrower, 40.0)
                found = detect_lanes_in_roi(
                    pixels, region, 3,
                    light_on_dark=image_light_on_dark(pixels), drawn_by_hand=True,
                )
                detections = [
                    {
                        "lane_index": lane["lane_index"],
                        "bands": [
                            {
                                "band_rect": QRectF(*band["band_rect"]),
                                "signal_rect": QRectF(*band["signal_rect"]),
                                "row_index": band["row_index"],
                            }
                            for band in lane["bands"]
                        ],
                    }
                    for lane in found["lanes"]
                ]
                crop = calculate_band_auto_fit(
                    detections,
                    search_roi=QRectF(*region),
                    image_width=530,
                    image_height=300,
                    alignment="auto",
                    expected_lane_count=3,
                ).crop_box
                self.assertGreaterEqual(crop.x, region[0] - 1e-6)
                self.assertLessEqual(crop.x + crop.w, region[0] + region[2] + 1e-6)

    def test_missing_expected_lanes_is_low_confidence(self) -> None:
        result = calculate_band_auto_fit(
            [_lane(1, 20, 42)],
            search_roi=QRectF(0, 0, 120, 100),
            image_width=120,
            image_height=100,
            expected_lane_count=4,
        )
        self.assertTrue(result.low_confidence)
        self.assertLess(result.confidence, 0.55)

    def test_zero_implicit_lane_padding_keeps_requested_horizontal_margin(self) -> None:
        result = calculate_band_auto_fit(
            [_lane(1, 20, 42), _lane(2, 50, 42), _lane(3, 80, 42)],
            search_roi=QRectF(10, 10, 110, 90),
            image_width=150,
            image_height=120,
            horizontal_margin_px=1,
            vertical_margin_px=1,
            expected_lane_count=3,
        )
        self.assertAlmostEqual(result.crop_box.x, 19.0)
        self.assertAlmostEqual(result.crop_box.x + result.crop_box.w, 101.0)

    def test_crop_margins_are_exact_around_signal_not_lane_boxes(self) -> None:
        lanes = [_lane(1, 20, 40, 20), _lane(2, 50, 40, 20)]
        lanes[0]["bands"][0]["signal_rect"] = QRectF(24, 45, 12, 8)
        lanes[1]["bands"][0]["signal_rect"] = QRectF(54, 45, 12, 8)
        result = calculate_band_auto_fit(
            lanes,
            search_roi=QRectF(0, 0, 100, 90),
            image_width=120,
            image_height=100,
            horizontal_margin_px=3,
            vertical_margin_px=2,
            expected_lane_count=2,
        )
        self.assertEqual(result.crop_box, ImageBBox(21.0, 43.0, 48.0, 12.0))

    def test_tall_signal_crop_stays_tight_regardless_of_frame_shape(self) -> None:
        lanes = [_lane(1, 80, 40, 20), _lane(2, 110, 40, 20)]
        result = calculate_band_auto_fit(
            lanes,
            search_roi=QRectF(60, 20, 100, 70),
            image_width=240,
            image_height=120,
            horizontal_margin_px=5,
            vertical_margin_px=5,
            expected_lane_count=2,
        )
        self.assertEqual(result.crop_box, ImageBBox(75.0, 35.0, 60.0, 30.0))
        self.assertLessEqual(result.crop_box.x, 80.0)
        self.assertGreaterEqual(result.crop_box.x + result.crop_box.w, 130.0)
        self.assertLessEqual(result.crop_box.y, 40.0)
        self.assertGreaterEqual(result.crop_box.y + result.crop_box.h, 60.0)

    def test_wide_signal_crop_does_not_add_vertical_whitespace(self) -> None:
        lanes = [_lane(1, 50, 50), _lane(2, 100, 50), _lane(3, 150, 50)]
        result = calculate_band_auto_fit(
            lanes,
            search_roi=QRectF(30, 20, 160, 70),
            image_width=240,
            image_height=120,
            horizontal_margin_px=5,
            vertical_margin_px=5,
            expected_lane_count=3,
        )
        self.assertEqual(result.crop_box, ImageBBox(45.0, 45.0, 130.0, 20.0))

    def test_tight_crop_clips_only_requested_margin_at_source_edge(self) -> None:
        result = calculate_band_auto_fit(
            [_lane(1, 0, 2, 10), _lane(2, 30, 2, 10)],
            search_roi=QRectF(0, 0, 70, 40),
            image_width=100,
            image_height=80,
            horizontal_margin_px=0,
            vertical_margin_px=2,
            expected_lane_count=2,
        )
        self.assertEqual(result.crop_box, ImageBBox(0.0, 0.0, 50.0, 14.0))
        self.assertGreaterEqual(result.crop_box.y, 0.0)
        self.assertGreaterEqual(result.crop_box.y + result.crop_box.h, 12.0)

    def test_small_peak_jitter_keeps_one_continuous_source_strip(self) -> None:
        lanes = [
            _lane(1, 20, 42, 12),
            _lane(2, 50, 43, 12),
            _lane(3, 80, 41, 12),
            _lane(4, 110, 42, 12),
        ]
        for lane, peak in zip(lanes, (48.0, 49.0, 47.0, 48.0)):
            lane["bands"][0]["peak_y"] = peak
        result = calculate_band_auto_fit(
            lanes,
            search_roi=QRectF(10, 30, 140, 40),
            image_width=160,
            image_height=100,
            horizontal_margin_px=2,
            vertical_margin_px=2,
            alignment="auto",
            expected_lane_count=4,
        )

    def test_auto_alignment_uses_stable_top_edge_for_downward_smear(self) -> None:
        lanes = [
            _lane(1, 20, 42, 10),
            _lane(2, 50, 42, 10),
            _lane(3, 80, 42, 10),
            _lane(4, 110, 42, 30),
        ]
        for lane in lanes:
            lane["bands"][0]["row_center"] = 47.0
        result = calculate_band_auto_fit(
            lanes,
            search_roi=QRectF(10, 10, 140, 90),
            image_width=160,
            image_height=120,
            horizontal_margin_px=1,
            vertical_margin_px=2,
            alignment="auto",
            expected_lane_count=4,
        )
        self.assertEqual(result.alignment_used, "top")
        self.assertEqual(result.row_anchor_y, 47.0)
        self.assertLessEqual(result.crop_box.y, 40.0)
        self.assertGreaterEqual(
            result.crop_box.y + result.crop_box.h,
            74.0,
        )

    def test_staggered_signal_peaks_keep_one_continuous_source_crop(self) -> None:
        first = _lane(1, 20, 40, 14)
        second = _lane(2, 50, 50, 24)
        first["bands"][0]["peak_y"] = 46.0
        second["bands"][0]["peak_y"] = 56.0
        result = calculate_band_auto_fit(
            [first, second],
            search_roi=QRectF(10, 20, 90, 70),
            image_width=120,
            image_height=100,
            horizontal_margin_px=2,
            vertical_margin_px=3,
            alignment="auto",
            expected_lane_count=2,
        )
        self.assertEqual(result.alignment_used, "peak")
        first_peak_in_crop = 46.0 - result.crop_box.y
        second_peak_in_crop = 56.0 - result.crop_box.y
        self.assertAlmostEqual(
            second_peak_in_crop - first_peak_in_crop,
            10.0,
        )

    def test_out_of_band_local_peak_coordinate_cannot_create_tall_frame(self) -> None:
        lanes = [_lane(1, 20, 70, 12), _lane(2, 50, 72, 12)]
        lanes[0]["bands"][0]["peak_y"] = 8.0
        lanes[1]["bands"][0]["peak_y"] = 10.0
        result = calculate_band_auto_fit(
            lanes,
            search_roi=QRectF(10, 60, 90, 30),
            image_width=120,
            image_height=100,
            horizontal_margin_px=2,
            vertical_margin_px=2,
            alignment="auto",
            expected_lane_count=2,
        )
        self.assertNotEqual(result.alignment_used, "peak")
        self.assertLessEqual(result.crop_box.h, 20.0)

    def test_requested_missing_row_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            calculate_band_auto_fit(
                [_lane(1, 20, 42)],
                search_roi=QRectF(0, 0, 120, 100),
                image_width=120,
                image_height=100,
                target_row=2,
            )

    def test_lane_fit_detection_feeds_one_crop_for_dark_bands_on_light_background(self) -> None:
        """The detector Auto-Fit uses finds four dark bands; the crop hugs them."""
        from core.lane_auto_detect import detect_lanes_in_roi

        image = Image.new("L", (420, 120), 245)
        draw = ImageDraw.Draw(image)
        for index in range(4):
            draw.rounded_rectangle(
                (25 + index * 95, 45, 90 + index * 95, 70), radius=10, fill=25,
            )
        pixels = np.asarray(image.filter(ImageFilter.GaussianBlur(3)), dtype=np.uint8)

        crops = []
        for roi in (QRectF(10, 20, 400, 80), QRectF(0, 0, 420, 120)):
            found = detect_lanes_in_roi(
                pixels, (roi.x(), roi.y(), roi.width(), roi.height()), 4,
            )
            self.assertFalse(found["light_on_dark"])
            detections = [
                {
                    "lane_index": lane["lane_index"],
                    "lane_rect": QRectF(*lane["lane_rect"]),
                    "bands": [
                        {
                            "band_index": band["band_index"],
                            "row_index": band["row_index"],
                            "band_rect": QRectF(*band["band_rect"]),
                            "signal_rect": QRectF(*band["signal_rect"]),
                        }
                        for band in lane["bands"]
                    ],
                }
                for lane in found["lanes"]
            ]
            self.assertEqual(len(detections), 4)
            self.assertEqual(sum(len(lane["bands"]) for lane in detections), 4)
            result = calculate_band_auto_fit(
                detections,
                search_roi=roi,
                image_width=420,
                image_height=120,
                horizontal_margin_px=0,
                vertical_margin_px=0,
                alignment="auto",
                expected_lane_count=4,
            )
            crops.append(result.crop_box)

        # The crop spans the four bands and nothing else, whatever box was drawn.
        for crop in crops:
            self.assertLess(crop.x, 40)
            self.assertGreater(crop.x + crop.w, 360)
            self.assertLess(crop.h, 60)
        self.assertAlmostEqual(crops[0].x, crops[1].x, delta=4)
        self.assertAlmostEqual(crops[0].w, crops[1].w, delta=6)


class BandSpansInBoxesTests(unittest.TestCase):
    """The band's own top and bottom inside its roomier measuring box."""

    @staticmethod
    def _blot(band_tops: list[int], thickness: int = 6, dark_bands: bool = False) -> np.ndarray:
        image = np.full((80, 40 * len(band_tops)), 1000.0)
        for lane, top in enumerate(band_tops):
            image[top:top + thickness, lane * 40 + 8:lane * 40 + 32] = 30000.0
        return (60000.0 - image) if dark_bands else image

    def test_span_is_the_band_not_the_box(self) -> None:
        image = self._blot([30, 30, 30])
        boxes = [(lane * 40 + 6.0, 24.0, 28.0, 18.0) for lane in range(3)]
        for dark_bands in (False, True):
            pixels = self._blot([30, 30, 30], dark_bands=dark_bands)
            spans = band_spans_in_boxes(pixels, boxes, light_on_dark=not dark_bands)
            for top, bottom in spans:
                self.assertTrue(28 <= top <= 30, top)
                self.assertTrue(36 <= bottom <= 38, bottom)
        self.assertEqual(image.shape, (80, 120))

    def test_boxes_that_follow_a_slanted_row_keep_their_own_offsets(self) -> None:
        tops = [30, 32, 34]
        pixels = self._blot(tops)
        boxes = [(lane * 40 + 6.0, top - 6.0, 28.0, 18.0) for lane, top in enumerate(tops)]
        spans = band_spans_in_boxes(pixels, boxes, light_on_dark=True)
        for (top, bottom), band_top in zip(spans, tops):
            self.assertTrue(band_top - 2 <= top <= band_top, (top, band_top))
            self.assertTrue(band_top + 6 <= bottom <= band_top + 8, (bottom, band_top))

    def test_an_empty_lane_does_not_change_the_row(self) -> None:
        pixels = self._blot([30, 30, 30])
        pixels[:, 40:80] = 1000.0
        boxes = [(lane * 40 + 6.0, 24.0, 28.0, 18.0) for lane in range(3)]
        spans = band_spans_in_boxes(pixels, boxes, light_on_dark=True)
        self.assertEqual(len(set(spans)), 1)
        self.assertTrue(28 <= spans[0][0] <= 30 and 36 <= spans[0][1] <= 38, spans[0])

    def test_no_band_keeps_the_boxes(self) -> None:
        pixels = np.full((80, 120), 1000.0)
        boxes = [(lane * 40 + 6.0, 24.0, 28.0, 18.0) for lane in range(3)]
        self.assertEqual(
            band_spans_in_boxes(pixels, boxes, light_on_dark=True),
            [(24.0, 42.0)] * 3,
        )


class EqualizeStripHeightsTests(unittest.TestCase):
    """Strips of one figure panel share one frame height, without stretching."""

    def test_shorter_strips_grow_to_the_tallest_and_keep_their_width(self) -> None:
        from core.band_auto_fit import equalize_strip_heights

        strips = [
            {"crop": (50.0, 70.0, 200.0, 40.0), "frame_width": 300.0, "image_height": 260.0},
            {"crop": (50.0, 160.0, 200.0, 20.0), "frame_width": 300.0, "image_height": 260.0},
        ]

        fitted = equalize_strip_heights(strips)

        self.assertEqual([round(item["frame_height"], 6) for item in fitted], [60.0, 60.0])
        self.assertEqual(fitted[0]["crop"], (50.0, 70.0, 200.0, 40.0))
        x, y, w, h = fitted[1]["crop"]
        self.assertEqual((x, w), (50.0, 200.0))
        self.assertEqual((y, h), (150.0, 40.0))  # 10 px more above and below the band

    def test_every_strip_keeps_its_own_proportions(self) -> None:
        from core.band_auto_fit import equalize_strip_heights

        strips = [
            {"crop": (10.0, 30.0, 180.0, 30.0), "frame_width": 300.0, "image_height": 260.0},
            {"crop": (40.0, 90.0, 400.0, 30.0), "frame_width": 300.0, "image_height": 520.0},
        ]

        for item in equalize_strip_heights(strips):
            _x, _y, w, h = item["crop"]
            self.assertAlmostEqual(300.0 * h / w, item["frame_height"])
            self.assertAlmostEqual(item["frame_height"], 50.0)

    def test_growth_stays_inside_the_source_image(self) -> None:
        from core.band_auto_fit import equalize_strip_heights

        strips = [
            {"crop": (0.0, 100.0, 200.0, 80.0), "frame_width": 300.0, "image_height": 260.0},
            {"crop": (0.0, 5.0, 200.0, 20.0), "frame_width": 300.0, "image_height": 260.0},
            {"crop": (0.0, 10.0, 200.0, 20.0), "frame_width": 300.0, "image_height": 50.0},
        ]

        fitted = equalize_strip_heights(strips)

        self.assertEqual(fitted[1]["crop"], (0.0, 0.0, 200.0, 80.0))  # shifted down off the top edge
        self.assertEqual(fitted[2]["crop"], (0.0, 0.0, 200.0, 50.0))  # image only 50 px tall
        self.assertAlmostEqual(fitted[2]["frame_height"], 75.0)

    def test_the_frames_of_every_panel_end_up_with_one_height_after_auto_fit(self) -> None:
        from types import SimpleNamespace

        from core.figure_project import BlotSlot
        from gui.figure_mode_window import FigureModeWindow

        def slot(box: ImageBBox, height_pt: float, *, auto: bool = True) -> BlotSlot:
            return BlotSlot(
                label="", mw_marker="", source_image_path="blot.tif", bounding_box=box,
                preserve_image_aspect=auto, display_height_pt=height_pt,
                saved_preview_path="old.png",
            )

        thick = slot(ImageBBox(50, 70, 200, 40), 60.0)
        thin = slot(ImageBBox(50, 160, 200, 20), 30.0)
        manual = slot(ImageBBox(0, 0, 100, 10), 22.0, auto=False)
        empty = BlotSlot(label="", mw_marker="", source_image_path="", bounding_box=None)
        # The strips of a second panel stand beside those of the first one.
        beside = slot(ImageBBox(50, 200, 200, 30), 45.0)
        empty_beside = BlotSlot(label="", mw_marker="", source_image_path="", bounding_box=None)
        window = SimpleNamespace(
            _project=SimpleNamespace(panels=[
                SimpleNamespace(blot_slots=[thick, thin, manual, empty]),
                SimpleNamespace(blot_slots=[beside, empty_beside]),
            ]),
            _presentation_image_height=lambda _slot: 260.0,
        )

        FigureModeWindow._level_strip_heights(window, 300.0)

        self.assertEqual((thick.display_height_pt, thin.display_height_pt), (60.0, 60.0))
        # The other panel follows, and so do the frames that are still empty.
        self.assertEqual(beside.display_height_pt, 60.0)
        self.assertEqual((beside.bounding_box.y, beside.bounding_box.h), (195.0, 40.0))
        self.assertEqual((empty.display_height_pt, empty_beside.display_height_pt), (60.0, 60.0))
        self.assertEqual(
            (thin.bounding_box.x, thin.bounding_box.y, thin.bounding_box.w, thin.bounding_box.h),
            (50, 150.0, 200, 40.0),
        )
        self.assertEqual(thin.saved_preview_path, "")       # stale preview dropped
        self.assertEqual(thick.saved_preview_path, "old.png")  # untouched strip keeps its preview
        self.assertEqual(manual.display_height_pt, 22.0)    # manually filled frames are left alone
        self.assertEqual(manual.bounding_box.h, 10)

    def test_panel_gets_shorter_again_when_the_tallest_strip_is_refitted_tighter(self) -> None:
        from types import SimpleNamespace

        from core.figure_project import BlotSlot
        from gui.figure_mode_window import FigureModeWindow

        def slot(fit: ImageBBox, shown: ImageBBox, height_pt: float) -> BlotSlot:
            return BlotSlot(
                label="", mw_marker="", source_image_path="blot.tif", bounding_box=shown,
                preserve_image_aspect=True, display_height_pt=height_pt, fit_box=fit,
            )

        # Both strips were levelled to 60 pt earlier; the first has now been
        # re-fitted to a 20 px tall crop, the second was always 20 px tall.
        refitted = slot(ImageBBox(50, 80, 200, 20), ImageBBox(50, 80, 200, 20), 30.0)
        other = slot(ImageBBox(50, 160, 200, 20), ImageBBox(50, 150, 200, 40), 60.0)
        window = SimpleNamespace(
            _project=SimpleNamespace(panels=[SimpleNamespace(blot_slots=[refitted, other])]),
            _presentation_image_height=lambda _slot: 260.0,
        )

        FigureModeWindow._level_strip_heights(window, 300.0)

        self.assertEqual((refitted.display_height_pt, other.display_height_pt), (30.0, 30.0))
        self.assertEqual((other.bounding_box.y, other.bounding_box.h), (160, 20))

    def test_single_strip_is_left_alone(self) -> None:
        from core.band_auto_fit import equalize_strip_heights

        strips = [{"crop": (5.0, 6.0, 100.0, 25.0), "frame_width": 200.0, "image_height": 300.0}]
        self.assertEqual(
            equalize_strip_heights(strips),
            [{"crop": (5.0, 6.0, 100.0, 25.0), "frame_height": 50.0}],
        )



if __name__ == "__main__":
    unittest.main()