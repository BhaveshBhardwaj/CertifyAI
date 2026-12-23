"""Encrypted storage for text extracted from uploaded documents."""

from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from .config import ConfigError


def _cipher(key: str) -> Fernet:
    if not key:
        raise ConfigError("SECRET_KEY is not set. Create one with `python get_key.py`.")
    try:
        return Fernet(key.encode())
    except ValueError as error:
        raise ConfigError("SECRET_KEY is not a valid Fernet key") from error


def save_encrypted(path: Path, text: str, key: str) -> None:
    token = _cipher(key).encrypt(text.encode("utf-8"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(token)


def load_encrypted(path: Path, key: str) -> str:
    try:
        return _cipher(key).decrypt(path.read_bytes()).decode("utf-8")
    except InvalidToken as error:
        raise ConfigError(f"{path.name} was encrypted with a different SECRET_KEY") from error
