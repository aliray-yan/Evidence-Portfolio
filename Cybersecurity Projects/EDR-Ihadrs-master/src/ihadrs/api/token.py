"""
Module: api.token
Purpose: Provides the API token. Without one of your own, a random token is
         created on the first run and kept in <data_dir>/api_token.
Owner: api
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Optional

from loguru import logger

from ihadrs.core.config import IHADRSConfig

TOKEN_FILE_NAME = "api_token"

# Tokens that were printed in this project's files. Everybody knows them.
PUBLIC_TOKENS = frozenset({"ihadrs", "ihadrs-changeme", "change-me"})

_MIN_LENGTH = 32


def read_token(data_dir: Path) -> Optional[str]:
    """Return the generated token, or None if there is no usable one."""
    try:
        token = (Path(data_dir) / TOKEN_FILE_NAME).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return token if len(token) >= _MIN_LENGTH else None


def resolve_token(config: IHADRSConfig) -> str:
    """Return your own token if one is set, otherwise the generated one."""
    own = config.api.token.get_secret_value() if config.api.token else ""
    if own and own not in PUBLIC_TOKENS:
        return own
    if own:
        logger.warning(
            "The configured API token is publicly known, so it is ignored. "
            "A random token is used instead."
        )

    token = read_token(config.app.data_dir)
    if token:
        return token

    token = secrets.token_urlsafe(32)
    path = Path(config.app.data_dir) / TOKEN_FILE_NAME
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        # Created readable by its owner only (Windows uses the folder's rights)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(token)
        logger.info("New API token stored in {path}", path=path)
    except OSError as exc:
        logger.error(
            "Could not store the API token: {exc}. It changes at every start.", exc=exc
        )
    return token
