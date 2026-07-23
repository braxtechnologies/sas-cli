import io
import os
import tarfile

import pytest

from sas_cli.lib.archive import UnsafeArchiveError, safe_extractall


def _make_tar(path, entries):
    """Create a tar.gz at `path`. `entries` is a list of (name, data) for
    regular files, or a tarfile.TarInfo (already configured) for special
    members such as symlinks."""
    with tarfile.open(path, "w:gz") as tar:
        for entry in entries:
            if isinstance(entry, tarfile.TarInfo):
                tar.addfile(entry)
                continue
            name, data = entry
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


class TestSafeExtractall:
    def test_extracts_regular_files(self, tmp_path):
        archive = tmp_path / "good.tar.gz"
        _make_tar(archive, [("sas-cli.conf", b"[General]\n"), ("sas/data.txt", b"ok")])
        dest = tmp_path / "out"
        dest.mkdir()

        with tarfile.open(archive) as tar:
            safe_extractall(tar, str(dest))

        assert (dest / "sas-cli.conf").read_bytes() == b"[General]\n"
        assert (dest / "sas" / "data.txt").read_bytes() == b"ok"

    def test_rejects_parent_traversal(self, tmp_path):
        archive = tmp_path / "evil.tar.gz"
        _make_tar(archive, [("../escape.txt", b"pwned")])
        dest = tmp_path / "out"
        dest.mkdir()

        with tarfile.open(archive) as tar:
            with pytest.raises(UnsafeArchiveError):
                safe_extractall(tar, str(dest))

        # Nothing must have been written outside the destination.
        assert not (tmp_path / "escape.txt").exists()

    def test_rejects_absolute_path(self, tmp_path):
        archive = tmp_path / "abs.tar.gz"
        _make_tar(archive, [("/tmp/sas-cli-abs-escape", b"pwned")])
        dest = tmp_path / "out"
        dest.mkdir()

        with tarfile.open(archive) as tar:
            with pytest.raises(UnsafeArchiveError):
                safe_extractall(tar, str(dest))

    def test_rejects_symlink_escaping_destination(self, tmp_path):
        archive = tmp_path / "symlink.tar.gz"
        link = tarfile.TarInfo("link")
        link.type = tarfile.SYMTYPE
        link.linkname = "../../etc/passwd"
        _make_tar(archive, [link])
        dest = tmp_path / "out"
        dest.mkdir()

        with tarfile.open(archive) as tar:
            with pytest.raises(UnsafeArchiveError):
                safe_extractall(tar, str(dest))

    def test_is_unsafe_error_a_tarerror(self):
        # restore() catches tarfile.TarError; UnsafeArchiveError must be caught too.
        assert issubclass(UnsafeArchiveError, tarfile.TarError)
