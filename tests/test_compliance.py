from agel_db_upload import compliance


def test_stamp_name_is_compliant():
    blocked, summary = compliance.check("AGEL000316-334804A_F140W_image_L3_v.03.01.2025.png",
                                        "enforce", "agel_figure_table", target_name="AGEL000316-334804A")
    assert not blocked and summary == ""


def test_bad_extension_blocks_only_in_enforce():
    name = "AGEL000316-334804A_image_L3.tiff"
    assert compliance.check(name, "enforce", "agel_figure_table")[0] is True
    assert compliance.check(name, "warn", "agel_figure_table") == (False, "block:bad-extension")
    assert compliance.check(name, "off", "agel_figure_table") == (False, "")


def test_missing_level_flag_only_warns():
    blocked, summary = compliance.check("AGEL_plot.png", "enforce", "agel_figure_table")
    assert not blocked and "missing-level-flag" in summary


def test_ignored_files_are_logged_and_blocked(tmp_path, monkeypatch):
    import csv, sys
    from agel_db_upload import hst_airtable
    stamps = tmp_path / "stamps"; stamps.mkdir()
    (stamps / "AGEL000316-334804A_F140W_image_L3_v.03.01.2025.png").write_bytes(b"x")
    (stamps / "AGEL000316-334804A_image_L3.tiff").write_bytes(b"x")
    (tmp_path / "cat.csv").write_text("objname,record-id,HST Imaging\nAGEL000316-334804A,recA,\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["x", "--stamps-dir", str(stamps), "--catalog-csv", "cat.csv", "--no-gui"])
    hst_airtable.main()
    rows = list(csv.DictReader(open(next((tmp_path / "audit_logs").glob("*.csv")))))
    bad = [r for r in rows if r["file"].endswith(".tiff")][0]
    assert bad["action"] == "SKIP_NONCOMPLIANT" and "block:bad-extension" in bad["compliance"]
    assert any(r["action"] == "DRYRUN_ADD" for r in rows)
