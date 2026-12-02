"""
Where the login credentials live: ``<config dir>/credentials.json``.

The directory is created ``0700`` and the file ``0600``. The file is created with its final
mode (never created and then restricted) and written atomically, so a reader sees either the
old complete file or the new complete file. The OS keychain is a later improvement.

Nothing here logs or formats a token: ``Credentials`` hides both tokens from its repr.
"""

from __future__ import annotations

import contextlib
import json
import os
import stat
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..._errors import AuthenticationError

CREDENTIALS_FILE_NAME = "credentials.json"
LOCK_FILE_NAME = "credentials.lock"

_IS_WINDOWS = sys.platform == "win32"

_DIR_MODE = 0o700


@dataclass(frozen=True)
class Credentials:
    """One CLI login. Times are Unix seconds."""

    access_token: str = field(repr=False)
    access_expires_at: int
    refresh_token: str = field(repr=False)
    session_expires_at: int
    client_id: str
    api_base_url: str
    oauth_url: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Credentials:
        return cls(
            access_token=_require(data, "access_token", str),
            access_expires_at=_require(data, "access_expires_at", int),
            refresh_token=_require(data, "refresh_token", str),
            session_expires_at=_require(data, "session_expires_at", int),
            client_id=_require(data, "client_id", str),
            api_base_url=_require(data, "api_base_url", str),
            oauth_url=_require(data, "oauth_url", str),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _require(data: dict[str, Any], key: str, kind: type) -> Any:
    value = data[key]

    # bool is an int subclass and is never a valid timestamp.
    if not isinstance(value, kind) or isinstance(value, bool):
        raise TypeError(key)

    return value


#
# Locations
#


def config_dir() -> Path:
    """``%APPDATA%\\getai`` on Windows, else ``$XDG_CONFIG_HOME/getai`` or ``~/.config/getai``."""
    if _IS_WINDOWS:
        base = os.environ.get("APPDATA")

        return Path(base) / "getai" if base else Path.home() / "AppData" / "Roaming" / "getai"

    base = os.environ.get("XDG_CONFIG_HOME")

    return (Path(base) if base else Path.home() / ".config") / "getai"


def credentials_path() -> Path:
    return config_dir() / CREDENTIALS_FILE_NAME


def lock_path() -> Path:
    return config_dir() / LOCK_FILE_NAME


#
# Read, write, delete
#


def load() -> Credentials | None:
    """The stored credentials, or ``None`` when nobody is logged in.

    Raises ``AuthenticationError`` when the file exists but can't be trusted: it is readable by
    other users (POSIX), or it isn't a valid credentials file. Neither case deletes the file.
    """
    path = credentials_path()

    try:
        with path.open("rb") as handle:
            mode = stat.S_IMODE(os.fstat(handle.fileno()).st_mode)

            if not _IS_WINDOWS and mode & 0o077:
                raise AuthenticationError(
                    f"{path} is accessible by other users (mode {mode:04o}). "
                    f"Run `chmod 600 {path}` or `getai login` again."
                )

            raw = handle.read()
    except FileNotFoundError:
        return None

    try:
        data = json.loads(raw)

        if not isinstance(data, dict):
            raise TypeError("credentials")

        return Credentials.from_dict(data)
    except (ValueError, KeyError, TypeError) as err:
        raise AuthenticationError(
            f"{path} is not a valid credentials file. Run `getai login` again."
        ) from err


def save(credentials: Credentials) -> None:
    """Atomically replace the credentials file. The new file is created ``0600``."""
    directory = ensure_config_dir()

    payload = json.dumps(credentials.to_dict()).encode("utf-8")

    # mkstemp creates the file 0600, so it is never readable by others, even briefly.
    # It is in the same directory so os.replace is atomic.
    fd, tmp_name = tempfile.mkstemp(dir=directory, prefix=".credentials-", suffix=".tmp")

    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())

        os.replace(tmp_name, credentials_path())
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp_name)

        raise


def delete() -> bool:
    """Remove the credentials file. ``True`` if there was one."""
    try:
        credentials_path().unlink()
    except FileNotFoundError:
        return False

    return True


def ensure_config_dir() -> Path:
    """Create the config directory (``0700``) if missing and return it."""
    directory = config_dir()

    directory.mkdir(mode=_DIR_MODE, parents=True, exist_ok=True)

    return directory
