
import os

from dataclasses import dataclass
from getpass import getpass
from pathlib import Path


class CredentialError(ValueError):
    """Raised when required credentials are unavailable."""


@dataclass(frozen=True, repr=False)
class Credentials:
    dexcom_username: str
    dexcom_password: str
    skylight_email: str
    skylight_password: str


def validate_credential(name, value):
    if not isinstance(value, str) or not value.strip():
        raise CredentialError(
            f"Required credential is empty: {name}"
        )

    return value


def read_secret(name, secrets_dir):
    path = Path(secrets_dir) / name

    try:
        value = path.read_text(
            encoding="utf-8"
        ).rstrip("\r\n")

    except FileNotFoundError as error:
        raise CredentialError(
            f"Required secret not found: {name}"
        ) from error

    except (OSError, UnicodeError) as error:
        raise CredentialError(
            f"Unable to read secret: {name}"
        ) from error

    return validate_credential(name, value)


def load_credentials(
    mode=None,
    secrets_dir=None
):
    if mode is None:
        mode = os.environ.get(
            "CGM_CREDENTIAL_MODE",
            "interactive"
        )

    if secrets_dir is None:
        secrets_dir = os.environ.get(
            "CGM_SECRETS_DIR",
            "/run/secrets"
        )

    if mode == "interactive":
        return Credentials(
            dexcom_username=validate_credential(
                "dexcom_username",
                input("Dexcom username: ")
            ),
            dexcom_password=validate_credential(
                "dexcom_password",
                getpass("Dexcom password: ")
            ),
            skylight_email=validate_credential(
                "skylight_email",
                input("Skylight email: ")
            ),
            skylight_password=validate_credential(
                "skylight_password",
                getpass("Skylight password: ")
            )
        )

    if mode == "secrets":
        return Credentials(
            dexcom_username=read_secret(
                "dexcom_username", secrets_dir
            ),
            dexcom_password=read_secret(
                "dexcom_password", secrets_dir
            ),
            skylight_email=read_secret(
                "skylight_email", secrets_dir
            ),
            skylight_password=read_secret(
                "skylight_password", secrets_dir
            )
        )

    raise CredentialError(
        "CGM_CREDENTIAL_MODE must be "
        "'interactive' or 'secrets'."
    )
