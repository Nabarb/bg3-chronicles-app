"""Import from a zip (M1-16): only the save is unpacked, never outside a private folder."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from bg3chronicles.jobs import CancelToken
from bg3chronicles.snapshots import SnapshotStore
from bg3chronicles.snapshots import zipimport as zi
from tests.synth.save import build_save


def make_zip(path: Path, members: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return path


@pytest.fixture
def lsv_bytes(tmp_path: Path) -> bytes:
    return build_save(tmp_path / "Synthetic.lsv").read_bytes()


def code_of(path: Path) -> str:
    with pytest.raises(zi.ZipSaveError) as err:
        zi.inspect_zip(path)
    return err.value.code


def test_inspect_finds_save_and_its_thumbnail(tmp_path: Path) -> None:
    z = make_zip(
        tmp_path / "a.zip",
        {
            "Folder/Save.lsv": b"x",
            "Folder/save.webp": b"t",
            "Other/Save.WebP": b"wrong folder",
            "Folder/": b"",
        },
    )
    found = zi.inspect_zip(z)
    assert found.lsv.filename == "Folder/Save.lsv"
    assert found.thumbnail is not None and found.thumbnail.filename == "Folder/save.webp"
    found = zi.inspect_zip(make_zip(tmp_path / "b.zip", {"Save.lsv": b"x"}))
    assert found.thumbnail is None


def test_inspect_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"PK nope")
    assert code_of(bad) == "not_a_zip"
    assert code_of(make_zip(tmp_path / "e.zip", {"x.txt": b""})) == "zip_without_save"
    many = make_zip(tmp_path / "m.zip", {"a.lsv": b"", "b/b.LSV": b""})
    with pytest.raises(zi.ZipSaveError) as err:
        zi.inspect_zip(many)
    assert err.value.params == {"count": 2}
    monkeypatch.setattr(zi, "MAX_SAVE_BYTES", 3)
    assert code_of(make_zip(tmp_path / "big.zip", {"a.lsv": b"1234"})) == "zip_save_too_large"


def test_encrypted_member_is_refused(tmp_path: Path) -> None:
    z = make_zip(tmp_path / "enc.zip", {"a.lsv": b"x"})
    raw = bytearray(z.read_bytes())
    # set the "encrypted" flag in the local header and in the central directory entry
    raw[6] |= 1
    central = raw.index(b"PK\x01\x02")
    raw[central + 8] |= 1
    z.write_bytes(bytes(raw))
    assert code_of(z) == "zip_encrypted"


def test_job_imports_and_cleans_up(tmp_path: Path, lsv_bytes: bytes) -> None:
    # a crafted name cannot escape: only the last component is used
    z = make_zip(tmp_path / "s.zip", {"../../evil/Synthetic.lsv": lsv_bytes})
    store = SnapshotStore.open(tmp_path / "camp")
    job = zi.import_zip_job(store, z, zi.inspect_zip(z), "Sessione 05", delete_zip=True).run()
    assert job.state == "done", job.error
    assert job.result is not None and job.result.status == "imported"
    assert job.result.meta["lsv_file"] == "save/Synthetic.lsv"
    assert not z.exists() and not (tmp_path / "evil").exists()
    assert not list(tmp_path.parent.glob("evil"))


def test_job_keeps_zip_unless_asked(tmp_path: Path, lsv_bytes: bytes) -> None:
    z = make_zip(tmp_path / "s.zip", {"Synthetic.lsv": lsv_bytes, "Synthetic.WebP": b"thumb"})
    store = SnapshotStore.open(tmp_path / "camp")
    job = zi.import_zip_job(store, z, zi.inspect_zip(z), extract=False).run()
    assert job.state == "done" and z.exists()
    sid = job.result.meta["snapshot_id"] if job.result else ""
    assert (store.path(sid) / "thumbnail.webp").read_bytes() == b"thumb"


def test_unpack_stops_past_the_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    z = make_zip(tmp_path / "s.zip", {"a.lsv": b"x" * (3 << 20)})
    found = zi.inspect_zip(z)
    monkeypatch.setattr(zi, "MAX_SAVE_BYTES", 1 << 20)  # the header may lie about the size
    with zipfile.ZipFile(z) as zf, pytest.raises(zi.ZipSaveError):
        zi._unpack(zf, found.lsv, tmp_path / "out.lsv", lambda *_: None, CancelToken())


def test_job_can_be_cancelled(tmp_path: Path, lsv_bytes: bytes) -> None:
    z = make_zip(tmp_path / "s.zip", {"Synthetic.lsv": lsv_bytes})
    store = SnapshotStore.open(tmp_path / "camp")
    job = zi.import_zip_job(store, z, zi.inspect_zip(z))
    job.cancel()
    job.run()
    assert job.state == "cancelled" and store.snapshots() == []
