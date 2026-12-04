from agel_db_upload.hst_airtable import scan_stamps


def test_newest_stamp_wins(tmp_path):
    for n in ["AGEL000316-334804A_image_L3_v.01.05.2025.png",
              "AGEL000316-334804A_image_L3_v.03.01.2025.png",
              "AGEL000316-334804A_old.png", "notes.txt"]:
        (tmp_path / n).write_bytes(b"x")
    newest, ignored, superseded = scan_stamps(tmp_path)
    assert newest["AGEL000316-334804A"].name.endswith("v.03.01.2025.png")
    assert ignored == ["notes.txt"]
    assert len(superseded["AGEL000316-334804A"]) == 2
