"""What produced a result: build, libraries, acquisition, and what the texts say of it."""
from __future__ import annotations

import subprocess
from pathlib import Path

from core import provenance, report_text


def test_build_commit_of_a_source_folder_is_its_git_commit():
    root = Path(__file__).resolve().parent.parent
    try:
        head = subprocess.run(
            ["git", "rev-parse", "--short=10", "HEAD"],
            cwd=root, capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        head = ""
    provenance.build_commit.cache_clear()
    commit = provenance.build_commit()
    if head and not (root / "config" / provenance.BUILD_FILE).exists():
        assert commit in (head, f"{head}+changes")
        assert provenance.version_text("1.2.3") == f"1.2.3 (build {commit})"


def test_build_commit_written_by_the_installer_build_wins(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / provenance.BUILD_FILE).write_text("abc1234def\n", encoding="utf-8")
    monkeypatch.setattr(provenance, "_project_root", lambda: tmp_path)
    provenance.build_commit.cache_clear()
    try:
        assert provenance.build_commit() == "abc1234def"
        assert provenance.version_text("1.0.0") == "1.0.0 (build abc1234def)"
    finally:
        provenance.build_commit.cache_clear()


def test_version_without_a_known_build_is_the_plain_version(monkeypatch):
    monkeypatch.setattr(provenance, "build_commit", lambda: None)
    assert provenance.version_text("1.0.0") == "1.0.0"


def test_library_versions_name_what_the_numbers_are_calculated_with():
    versions = provenance.library_versions()
    for name in ("python", "numpy", "Pillow", "scipy", "pandas"):
        assert versions.get(name), name


def test_acquisition_is_read_from_an_image_lab_document(tmp_path):
    document = tmp_path / "blot.scn"
    document.write_bytes(
        b"MIME-Version: 1.0\r\n\r\n<root><scanner max_value=\"65535\" name=\"ChemiDoc MP\">"
        b"<exposure_time units=\"s\" value=\"12.5\"/></scanner></root>\x00\x01binary"
    )
    assert provenance.scn_acquisition(document) == {
        "exposure_time_s": 12.5,
        "scanner": {"max_value": "65535", "name": "ChemiDoc MP"},
    }


def test_other_files_and_missing_files_give_no_acquisition(tmp_path):
    picture = tmp_path / "blot.tif"
    picture.write_bytes(b"<exposure_time value=\"3\"/>")
    assert provenance.scn_acquisition(picture) == {}
    assert provenance.scn_acquisition(tmp_path / "gone.scn") == {}
    empty = tmp_path / "empty.scn"
    empty.write_bytes(b"no tags here")
    assert provenance.scn_acquisition(empty) == {}


# ── What the methods text says ───────────────────────────────────────────────


def _info(**extra):
    info = {
        "software": "WB Analyzer Pro 1.0.0 (build abc1234def)", "metric": "net",
        "targets": ["pERK"], "loadings": ["Vinculin"], "has_loading": True,
        "replicates": 3, "lane_names": ["Ctrl", "KD"], "baseline": "Ctrl",
        "saturated": [], "images": [],
    }
    info.update(extra)
    return info


def test_methods_name_the_build_and_the_sloped_background():
    text = report_text.methods_paragraph(_info())
    assert "WB Analyzer Pro 1.0.0 (build abc1234def)" in text
    assert "baseline was drawn under the band between the valleys" in text
    # The way of version 1.0 is still described when an experiment uses it.
    text = report_text.methods_paragraph(_info(background_method="strips"))
    assert "the strip with less signal was used alone" in text
    assert "slope across the box" in text


def test_methods_say_where_no_ratio_was_calculated():
    text = report_text.methods_paragraph(_info(
        no_ratio=[{"image": "blot.scn", "row": 2, "lanes": "3"},
                  {"image": "b2.scn", "row": 2, "lanes": "1–2"}],
    ))
    assert "No ratio was calculated" in text
    assert "blot.scn (row 2, lane 3); b2.scn (row 2, lanes 1–2)" in text
    assert "No ratio was calculated" not in report_text.methods_paragraph(_info())


def test_an_eight_bit_or_colour_image_is_called_a_display_export():
    info = _info(images=[
        {"name": "shot.png", "pixel_type": "uint8", "colour": True, "low": 0, "high": 255, "gamma": 1.0},
        {"name": "raw.scn", "pixel_type": "uint16", "colour": False, "low": 0, "high": 65535, "gamma": 1.0},
    ])
    text = report_text.methods_paragraph(info)
    assert "shot.png is an 8-bit or colour image" in text
    assert "raw.scn is" not in text
    assert any("8-bit or colour export" in note for note in report_text.before_you_submit(info))
    assert "8-bit" not in report_text.methods_paragraph(_info(images=info["images"][1:]))


def test_a_cut_band_is_on_the_list_before_submission():
    notes = report_text.before_you_submit(_info(
        cut_bands=[{"image": "blot.scn", "row": 1, "bands": "#2, #3"}],
    ))
    assert any("blot.scn, row 1 (#2, #3)" in note and "taller" in note for note in notes)
