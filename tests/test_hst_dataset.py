import hashlib

from agel_db_upload.hst_dataset import build_manifest, copy_stamps, make_plan, plan_stamps

OBJ = "AGEL001310+004004A"
STAMP = OBJ + "_F140W_20arcs_image_L3_v.12.03.2026.png"


def tree(tmp_path):
    data, stamps = tmp_path / "data", tmp_path / "stamps"
    hst = data / OBJ / "HST"
    (hst / "F140W").mkdir(parents=True)
    stamps.mkdir()
    (data / "README.txt").write_text("readme")
    (data / "targets.csv").write_text("x")
    (hst / "F140W" / "16773_F140W").mkdir()
    (hst / "F140W" / "16773_F140W" / "abc123xyz_flt.fits").write_bytes(b"raw")
    (hst / "F140W" / "16773_F140W" / "abc123xyz_flc.fits").write_bytes(b"raw")
    (hst / "F140W" / "a.fits").write_bytes(b"fits")
    (hst / ".DS_Store").write_bytes(b"x")
    (hst / f"{OBJ}_F140W_20arcs_image_L3_v.01.01.2026.png").write_bytes(b"old")
    (hst / f"{OBJ}_F140W_F200LP_RGB_image_L3.png").write_bytes(b"rgb")
    (stamps / STAMP).write_bytes(b"new")
    return data, stamps, hst


def test_dry_run_manifest_shows_new_stamp_without_writing(tmp_path):
    data, stamps, hst = tree(tmp_path)
    manifest, _ = build_manifest(data, plan_stamps(data, stamps))
    folder = "AGEL001310_004004A/HST"
    assert set(manifest) == {("", "README.txt"), (folder + "/F140W", "a.fits"), (folder, STAMP),
                             (folder, f"{OBJ}_F140W_F200LP_RGB_image_L3.png")}
    assert not (hst / STAMP).exists()


def test_copy_stamps_replaces_only_older_stamp_copies(tmp_path):
    data, stamps, hst = tree(tmp_path)
    copy_stamps(plan_stamps(data, stamps))
    assert sorted(p.name for p in hst.glob("*.png")) == sorted([STAMP, f"{OBJ}_F140W_F200LP_RGB_image_L3.png"])
    assert copy_stamps(plan_stamps(data, stamps))["already in place"] == 1
    manifest, _ = build_manifest(data, plan_stamps(data, stamps))   # a copied stamp is listed once
    assert ("AGEL001310_004004A/HST", STAMP) in manifest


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
