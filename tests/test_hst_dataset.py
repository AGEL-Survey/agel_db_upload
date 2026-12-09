import hashlib

from agel_db_upload.hst_dataset import (belongs_to, build_manifest, check_upload_set, copy_stamps, files_after,
                                         make_plan, plan_stamps)

OBJ = "AGEL001310+004004A"
STAMP = OBJ + "_F140W_20arcs_image_L3_v.12.03.2026.png"


def tree(tmp_path):
    data, stamps = tmp_path / "data", tmp_path / "stamps"
    hst = data / OBJ / "HST"
    (hst / "F140W").mkdir(parents=True)
    stamps.mkdir()
    (hst / f"{OBJ}_F140W_20arcs_image_L3_v.01.01.2026.png").write_bytes(b"old")
    (hst / f"{OBJ}_F140W_F200LP_RGB_image_L3.png").write_bytes(b"rgb")
    (stamps / STAMP).write_bytes(b"new")
    return data, stamps, hst


def bundle_tree(tmp_path):
    out = tmp_path / "bundles"
    (out / "postage_stamps").mkdir(parents=True)
    (out / "README.txt").write_text("readme")
    (out / "AGEL_HST_target_summary.csv").write_text(f"target,bundle\n{OBJ},{OBJ}.tar.gz\n")
    (out / f"{OBJ}.tar.gz").write_bytes(b"bundle")
    (out / "postage_stamps" / STAMP).write_bytes(b"png")
    (out / ".DS_Store").write_bytes(b"x")
    (out / f"._{OBJ}.tar.gz").write_bytes(b"x")
    (out / "notes.csv").write_text("x")
    return out


def test_manifest_of_bundle_folder(tmp_path):
    out = bundle_tree(tmp_path)
    manifest, excluded = build_manifest(out)
    assert set(manifest) == {("", "README.txt"), ("", "AGEL_HST_target_summary.csv"), ("", f"{OBJ}.tar.gz"),
                             ("postage_stamps", STAMP)}
    assert excluded == ["notes.csv"]
    assert set(build_manifest(out, {OBJ.upper()})[0]) == {("", f"{OBJ}.tar.gz"), ("postage_stamps", STAMP)}


def test_incomplete_upload_set_is_reported(tmp_path):
    out = bundle_tree(tmp_path)
    assert check_upload_set(out) == []
    (out / f"{OBJ}.tar.gz").rename(out / f"{OBJ}.tar.gz.part")
    assert len(check_upload_set(out)) == 2


def test_only_matches_a_targets_old_and_new_files():
    def entry(folder, name):
        return {"directoryLabel": folder, "label": name}

    only = {OBJ}
    assert belongs_to(entry("AGEL001310_004004A/HST/F140W", "a.fits"), only)
    assert belongs_to(entry("", f"{OBJ}.tar.gz"), only)
    assert belongs_to(entry("postage_stamps", STAMP), only)
    assert not belongs_to(entry("", "README.txt"), only)
    assert not belongs_to(entry("AGEL000316-334804A/HST", "a.fits"), only)


def test_file_count_after_run():
    plan = [("ADD", None, None, None)] * 3 + [("STALE", None, None, None)] * 5 + [("SKIP", None, None, None)]
    assert files_after(1200, plan, delete_stale=False) == 1203
    assert files_after(1200, plan, delete_stale=True) == 1198


def test_copy_stamps_replaces_only_older_stamp_copies(tmp_path):
    data, stamps, hst = tree(tmp_path)
    copy_stamps(plan_stamps(data, stamps))
    assert sorted(p.name for p in hst.glob("*.png")) == sorted([STAMP, f"{OBJ}_F140W_F200LP_RGB_image_L3.png"])
    assert copy_stamps(plan_stamps(data, stamps))["already in place"] == 1


def test_plan_actions(tmp_path):
    def local(name, content):
        p = tmp_path / name
        p.write_bytes(content)
        return p

    def remote(fid, folder, name, content):
        return {"directoryLabel": folder, "label": name,
                "dataFile": {"id": fid, "filesize": len(content), "md5": hashlib.md5(content).hexdigest()}}

    manifest = {("d", "same"): local("same", b"1"), ("d", "changed"): local("changed", b"22"),
                ("new", "moved"): local("moved", b"333"), ("d", "added"): local("added", b"4444")}
    entries = [remote(1, "d", "same", b"1"), remote(2, "d", "changed", b"xx"),
               remote(3, "old", "moved", b"333"), remote(4, "d", "gone", b"55555")]
    plan = make_plan(manifest, entries, lambda p: hashlib.md5(p.read_bytes()).hexdigest())
    assert {key[1]: action for action, key, _, _ in plan} == {
        "same": "SKIP", "changed": "REPLACE", "moved": "MOVE", "added": "ADD", "gone": "STALE"}


def run_main(monkeypatch, tmp_path, flags, n_old=1200):
    """Run a live upload against a fake Dataverse that refuses new files, as a dataset over the limit does."""
    from agel_db_upload import hst_dataset as h

    out = bundle_tree(tmp_path)
    monkeypatch.chdir(tmp_path)
    calls = []

    class Fake:
        def __init__(self, *args):
            pass

        def list_files(self, version):
            return "RELEASED", [{"directoryLabel": "old", "label": f"f{i}", "dataFile": {"id": i, "filesize": 9}}
                                for i in range(n_old)]

        def add_file(self, folder, path):
            calls.append("add")
            raise h.DVError(400, "Number of files can not exceed the maximum number of files allowed (1000).")

        def swap_file(self, entry, folder, path):
            calls.append(("swap", entry["dataFile"]["id"], folder, path.name))

        def delete(self, file_id):
            calls.append(("delete", file_id))

        def replace_file(self, entry, folder, path):
            calls.append("replace")

        def move_file(self, *args):
            calls.append("move")

    monkeypatch.setattr(h, "DatasetClient", Fake)
    monkeypatch.setenv("DATAVERSE_HST_DATASET_PID", "doi:10.7910/DVN/FAKE")
    monkeypatch.setenv("DATAVERSE_API_TOKEN", "fake")
    monkeypatch.setattr("sys.argv", ["x", "--bundles-dir", str(out), "--no-gui"] + flags)
    h.main()
    return calls


def test_over_the_limit_new_files_replace_stale_ones(monkeypatch, tmp_path):
    calls = run_main(monkeypatch, tmp_path, ["--delete-stale"])
    swaps = [c for c in calls if isinstance(c, tuple) and c[0] == "swap"]
    deletes = [c for c in calls if isinstance(c, tuple) and c[0] == "delete"]
    assert calls.count("add") == 0                      # swap mode is on from the start
    assert sorted(c[3] for c in swaps) == sorted(["README.txt", "AGEL_HST_target_summary.csv", f"{OBJ}.tar.gz", STAMP])
    assert {c[2] for c in swaps} == {"", "postage_stamps"}
    assert len(swaps) + len(deletes) == 1200 and not {c[1] for c in swaps} & {c[1] for c in deletes}


def test_over_the_limit_without_delete_stale_changes_nothing(monkeypatch, tmp_path):
    import pytest

    calls = []
    with pytest.raises(SystemExit):
        calls = run_main(monkeypatch, tmp_path, [])
    assert calls == []


def test_a_refused_add_switches_to_replacing(monkeypatch, tmp_path):
    calls = run_main(monkeypatch, tmp_path, ["--delete-stale"], n_old=990)   # draft looks small, limit still hit
    assert calls.count("add") == 1
    assert len([c for c in calls if isinstance(c, tuple) and c[0] == "swap"]) == 4
