"""Safe extraction of tar archives.

Guards against the "tar slip" path-traversal class (CVE-2007-4559): a crafted
archive whose members use `..`, absolute paths, or symlinks/hardlinks to write
files outside the intended destination directory.

Kept dependency-free and compatible with Python 3.10 (does not rely on the
`filter=` argument added to ``tarfile`` in 3.12).
"""

import os
import tarfile


class UnsafeArchiveError(tarfile.TarError):
    """A tar member would extract outside the destination directory."""


def _is_within(directory: str, target: str) -> bool:
    directory = os.path.realpath(directory)
    target = os.path.realpath(target)
    return target == directory or target.startswith(directory + os.sep)


def safe_extractall(archive: tarfile.TarFile, dest: str) -> None:
    """Extract all members of ``archive`` into ``dest``, refusing any member
    (or link target) that would resolve outside ``dest``.

    Raises:
        UnsafeArchiveError: if any member escapes the destination directory.
    """

    dest_real = os.path.realpath(dest)

    for member in archive.getmembers():
        member_path = os.path.join(dest, member.name)
        if not _is_within(dest_real, member_path):
            raise UnsafeArchiveError(
                f"Refusing to extract '{member.name}': path escapes '{dest}'"
            )

        # Symlinks and hardlinks can point outside the destination even when
        # the member name itself is well-behaved.
        if member.issym() or member.islnk():
            link_target = os.path.join(os.path.dirname(member_path), member.linkname)
            if not _is_within(dest_real, link_target):
                raise UnsafeArchiveError(
                    f"Refusing to extract link '{member.name}' -> "
                    f"'{member.linkname}': target escapes '{dest}'"
                )

    try:
        # Defense-in-depth: the stdlib 'data' filter (Python 3.12+) independently
        # blocks traversal, absolute paths and unsafe links.
        archive.extractall(dest, filter="data")
    except TypeError:
        # Python < 3.12 has no `filter` parameter; the checks above are the guard.
        archive.extractall(dest)
