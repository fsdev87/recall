"""Upload storage backends (D88)."""

import pytest

from app.config import get_settings
from app.services import storage


@pytest.mark.parametrize("backend", ["local", "database"])
def test_put_get_remove(backend, db, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "storage_backend", backend)
    monkeypatch.setattr(get_settings(), "upload_dir", tmp_path)
    storage.put(db, "abc.png", b"\x89PNG data", "image/png")
    db.commit()
    assert storage.get(db, "abc.png") == b"\x89PNG data"
    with storage.as_file(db, "abc.png") as path:
        assert path.read_bytes() == b"\x89PNG data"
    storage.remove(db, ["abc.png"])
    with pytest.raises(storage.NotStored):
        storage.get(db, "abc.png")


def test_names_cannot_escape_the_folder(db, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "storage_backend", "local")
    monkeypatch.setattr(get_settings(), "upload_dir", tmp_path / "uploads")
    storage.put(db, "../../evil.txt", b"x", "text/plain")
    assert (tmp_path / "uploads" / "evil.txt").exists()
    assert not (tmp_path / "evil.txt").exists()


def test_screenshot_upload_round_trips_through_the_database(client, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "storage_backend", "database")
    from app.services import screenshots

    monkeypatch.setattr(screenshots, "process", lambda db, entry: None)
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    entry = client.post("/entries/screenshot", files={"image": ("x.png", png, "image/png")}).json()
    image = client.get(f"/entries/{entry['id']}/image")
    assert image.status_code == 200 and image.content == png
    assert image.headers["content-type"] == "image/png"
    assert client.delete(f"/entries/{entry['id']}").status_code == 204
    assert client.get(f"/entries/{entry['id']}/image").status_code == 404
