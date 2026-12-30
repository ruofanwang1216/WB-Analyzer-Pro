"""The values of any tool on the bands of known amount, as error tables.

    python benchmark/score_known_bands.py VALUES.csv [VALUES.csv ...] [--truth BANDS.csv] [--out TABLES.md]

VALUES.csv: one line per band the tool measured, with the columns

    image,name,lane,value[,way]

``image`` as in the truth (with or without ``.tif``), ``name`` the band row (Target,
Loading, or Added for set E), ``lane`` counted from 1 at the left.  ``way`` names the
tool or the setting; without it the file name is the name.  A band the tool gave no
value for is left out (or its value left empty) and is counted as missing.

The truth is ``sets/hand_subset_bands.csv`` (the 424 bands of the 32 images that are
measured by hand, with their boxes and true amounts) unless ``--truth`` names another
table of the same columns.  Only numpy and pandas are needed.

What is printed, for every way side by side:

- made-up blots: ``band err`` (each band against lane 1 of its row), ``norm err``
  (target / loading against lane 1), ``amount`` (the value against the true amount;
  it means something only for a tool that reports sums of pixel values);
- a weak band under a strong one: the error of the weak band against its true amount,
  and ``norm err`` (weak / loading against lane 1), by distance and case;
- set E: the error against the true amount and against the strongest band of the
  row, by step (each step half the amount of the one before).
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
KEY = ["image", "name", "lane"]


def markdown(frame: pd.DataFrame) -> str:
    head = "| " + " | ".join(str(column) for column in frame.columns) + " |"
    rule = "|" + "---|" * len(frame.columns)
    body = ["| " + " | ".join("–" if (isinstance(cell, float) and not np.isfinite(cell)) else str(cell) for cell in line) + " |"
            for line in frame.itertuples(index=False)]
    return "\n".join([head, rule, *body])


def ratio_errors(table: pd.DataFrame, column: str) -> tuple[list[float], list[float], int]:
    """As ``three_ways.ratio_errors``: each band against lane 1 of its row, and
    target / loading against lane 1, in percent; and how many bands have no value."""
    band_errors, norm_errors, missing = [], [], 0
    for _image, blot in table.groupby("image", sort=True):
        value = {(row, lane): number for row, lane, number in zip(blot["name"], blot["lane"], blot[column])}
        true = {(row, lane): number for row, lane, number in zip(blot["name"], blot["lane"], blot["true"])}
        for (row, lane), amount in true.items():
            got = value.get((row, lane), np.nan)
            if not np.isfinite(got):
                missing += 1
                continue
            first = value.get((row, 1), np.nan)
            if lane > 1 and np.isfinite(first):
                band_errors.append(abs((got / first) / (amount / true[(row, 1)]) - 1) * 100)
        for lane in sorted({lane for _row, lane in true if lane > 1}):
            four = [value.get(key, np.nan) for key in (("Target", lane), ("Loading", lane), ("Target", 1), ("Loading", 1))]
            if all(np.isfinite(four)) and all(key in true for key in (("Target", lane), ("Loading", lane))):
                found = (four[0] / four[1]) / (four[2] / four[3])
                real = (true[("Target", lane)] / true[("Loading", lane)]) / (true[("Target", 1)] / true[("Loading", 1)])
                norm_errors.append(abs(found / real - 1) * 100)
    return band_errors, norm_errors, missing


def number(value: float, digits: int = 1) -> float:
    return round(float(value), digits) if np.isfinite(value) else float("nan")


def read_values(paths: list[Path]) -> pd.DataFrame:
    """All files as one table: way, image, name, lane, value."""
    parts = []
    for path in paths:
        part = pd.read_csv(path)
        absent = [column for column in (*KEY, "value") if column not in part.columns]
        if absent:
            raise SystemExit(f"{path}: no column {', '.join(absent)}")
        if "way" not in part.columns:
            part["way"] = path.stem
        part["image"] = part["image"].astype(str).str.replace(r"\.tif$", "", regex=True)
        parts.append(part[["way", *KEY, "value"]])
    values = pd.concat(parts, ignore_index=True)
    twice = values[values.duplicated(["way", *KEY], keep=False)]
    if len(twice):
        raise SystemExit(f"{len(twice)} lines give the same band twice (first: {twice.iloc[0].to_dict()})")
    return values


def tables(truth: pd.DataFrame, values: pd.DataFrame) -> str:
    ways = list(dict.fromkeys(values["way"]))
    wide = truth.copy()
    for way in ways:
        one = values[values["way"] == way].rename(columns={"value": way})
        unknown = one.merge(truth[KEY], on=KEY, how="left", indicator=True)
        unknown = unknown[unknown["_merge"] == "left_only"]
        if len(unknown):
            raise SystemExit(f"{way}: {len(unknown)} lines are no band of the truth (first: {unknown.iloc[0][KEY].to_dict()})")
        wide = wide.merge(one[[*KEY, way]], on=KEY, how="left")
    text: list[str] = []

    syn = wide[wide["set"] == "made-up blots"]
    if len(syn):
        text.append(f"## Made-up blots ({syn['image'].nunique()} blots, {len(syn)} bands)\n")
        text.append("`band err`: each band against lane 1 of its row; `norm err`: target / loading against "
                    "lane 1; `amount`: the value itself against the true amount (median, signed).\n")
        lines = []
        for way in ways:
            band, norm, missing = ratio_errors(syn, way)
            lines.append({
                "Way": way,
                "band err %": number(np.mean(band)) if band else float("nan"),
                "norm err median %": number(np.median(norm)) if norm else float("nan"),
                "norm err mean %": number(np.mean(norm)) if norm else float("nan"),
                "norm err max %": number(np.max(norm)) if norm else float("nan"),
                "amount %": number(((syn[way] / syn["true"] - 1) * 100).median()),
                f"missing of {len(syn)}": missing,
            })
        text.append(markdown(pd.DataFrame(lines)) + "\n")

    under = wide[wide["set"].isin(["under_open", "under_between"])]
    weak = under[under["name"] == "Target"].copy()
    if len(weak):
        text.append(f"## A weak band 10, 12 or 15 pixels under a strong one ({under['image'].nunique()} blots, "
                    f"{len(weak)} weak bands)\n")
        text.append("`alone`: nothing below the weak band; `between`: a third band the same distance below it.\n")
        weak["case"] = np.where(weak["set"] == "under_between", "between", "alone")
        for title, how in (("Signed error % of the weak band, median", "median"),
                           ("Absolute error % of the weak band, median", "abs")):
            lines = []
            for (case, distance), group in weak.groupby(["case", "distance"], sort=True):
                line = {"case": case, "distance px": int(distance)}
                for way in ways:
                    error = (group[way] / group["true"] - 1) * 100
                    line[way] = number(error.abs().median() if how == "abs" else error.median(), 0)
                lines.append(line)
            text.append(f"### {title}\n")
            text.append(markdown(pd.DataFrame(lines)) + "\n")
        text.append("### norm err % (weak / loading against lane 1), median\n")
        lines = []
        for (case, distance), group in weak.groupby(["case", "distance"], sort=True):
            blots = under[under["image"].isin(group["image"])]
            line = {"case": case, "distance px": int(distance)}
            for way in ways:
                _band, norm, _missing = ratio_errors(blots, way)
                line[way] = number(np.median(norm)) if norm else float("nan")
            lines.append(line)
        text.append(markdown(pd.DataFrame(lines)) + "\n")
        text.append("### Bands with no value\n")
        text.append(markdown(pd.DataFrame([{"Way": way, f"weak bands, of {len(weak)}": int(weak[way].isna().sum()),
                                            f"all bands, of {len(under)}": int(under[way].isna().sum())}
                                           for way in ways])) + "\n")

    added = wide[wide["set"] == "set E"]
    if len(added):
        text.append(f"## Set E, bands of known amount added on real blots ({added['image'].nunique()} rows of "
                    f"eight, {len(added)} bands)\n")
        text.append("Each step is half the amount of the one before; `peak / noise` is the height of the band "
                    "over the pixel noise of the bare membrane (median).\n")
        for title, how in (("Signed error %, median", "median"), ("Absolute error %, median", "abs")):
            lines = []
            for step, group in added.groupby("step", sort=True):
                line = {"step": int(step), "peak / noise": number(group["peak / noise"].median())}
                for way in ways:
                    error = (group[way] / group["true"] - 1) * 100
                    line[way] = number(error.abs().median() if how == "abs" else error.median())
                lines.append(line)
            text.append(f"### {title}\n")
            text.append(markdown(pd.DataFrame(lines)) + "\n")
        text.append("### Each band against the strongest of its row: absolute error %, median\n")
        lines = []
        strongest = added[added["step"] == 0].set_index("image")
        for step, group in added[added["step"] > 0].groupby("step", sort=True):
            line = {"step": int(step), "true ratio": f"1/{2 ** int(step)}"}
            for way in ways:
                first = strongest.loc[group["image"], way].to_numpy(dtype=float)
                real_first = strongest.loc[group["image"], "true"].to_numpy(dtype=float)
                error = ((group[way].to_numpy(dtype=float) / first) / (group["true"].to_numpy(dtype=float) / real_first) - 1) * 100
                line[way] = number(np.nanmedian(np.abs(error))) if np.isfinite(error).any() else float("nan")
            lines.append(line)
        text.append(markdown(pd.DataFrame(lines)) + "\n")
        text.append("### Bands with no value\n")
        text.append(markdown(pd.DataFrame([{"Way": way, f"of {len(added)}": int(added[way].isna().sum())}
                                           for way in ways])) + "\n")
    return "\n".join(text)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("values", type=Path, nargs="+", help="image,name,lane,value[,way]")
    parser.add_argument("--truth", type=Path, default=HERE / "sets" / "hand_subset_bands.csv")
    parser.add_argument("--out", type=Path, help="also write the tables to this file")
    arguments = parser.parse_args()
    truth = pd.read_csv(arguments.truth)
    truth["image"] = truth["image"].astype(str).str.replace(r"\.tif$", "", regex=True)
    text = tables(truth, read_values(arguments.values))
    if arguments.out:
        arguments.out.write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
