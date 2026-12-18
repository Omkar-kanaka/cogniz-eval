import pandas as pd

from cogniz_eval.report import COLUMNS, LAYOUT, Recorder, ResultRow


def test_layout_covers_every_field_once():
    fields = [f for f in ResultRow.__dataclass_fields__ if f != "multi_task"]
    assert sorted(attr for _, attr, _ in LAYOUT) == sorted(fields)


def test_write_round_trip_and_summary_tag_counts(tmp_path):
    rec = Recorder("run1", "2026-12-18")
    r = rec.new("TC-055", "GMV by category and month this year")
    r.result, r.issue_category, r.spec_rules_broken = (
        "FAIL",
        "Numbers wrong, Wrong proxy at product/category/city (SR-02)",
        "SR-02",
    )
    rec.new("TC-001", "GMV last month").result = "PASS"
    path = rec.write(tmp_path)

    res = pd.read_excel(path, sheet_name="Results")
    assert list(res.columns) == COLUMNS
    assert res.loc[0, "Spec rules broken"] == "SR-02"
    summary = dict(pd.read_excel(path, sheet_name="Summary", header=None).values.tolist())
    assert summary["FAIL"] == 1 and summary["PASS"] == 1
    assert summary["Wrong proxy at product/category/city (SR-02)"] == 1
