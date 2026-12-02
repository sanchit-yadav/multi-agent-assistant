import json
import os

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

GMAIL_SEND_SCOPES = ["https://www.googleapis.com/auth/gmail.send"]
GMAIL_READ_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
CALENDAR_SCOPES   = ["https://www.googleapis.com/auth/calendar.events"]
SCOPES            = GMAIL_SEND_SCOPES + GMAIL_READ_SCOPES + CALENDAR_SCOPES

BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
TOKEN_PATH = os.path.join(BASE_DIR, "token.json")
CREDS_PATH = os.path.join(BASE_DIR, "credentials.json")


class GoogleAuthError(RuntimeError):
    """Raised when Google OAuth credentials are missing, invalid, or lack required scopes."""


def _load_creds_from_info(raw_json: str, scopes: list[str]) -> Credentials:
    try:
        token_data = json.loads(raw_json)
    except json.JSONDecodeError as e:
        raise GoogleAuthError(f"Malformed Google OAuth token JSON: {e}") from e
    if not isinstance(token_data, dict):
        raise GoogleAuthError("Malformed Google OAuth token: expected a JSON object.")
    try:
        return Credentials.from_authorized_user_info(token_data, scopes)
    except Exception as e:
        raise GoogleAuthError(f"Invalid Google OAuth credentials payload: {e}") from e


def get_google_credentials(scopes: list[str] | None = None) -> Credentials:
    required_scopes = list(scopes) if scopes else list(SCOPES)
    creds: Credentials | None = None
    from_file = False

    env_token = os.getenv("GOOGLE_TOKEN_JSON", "").strip()
    if env_token:
        creds = _load_creds_from_info(env_token, required_scopes)
    elif os.path.exists(TOKEN_PATH):
        try:
            with open(TOKEN_PATH, encoding="utf-8") as f:
                creds = _load_creds_from_info(f.read(), required_scopes)
            from_file = True
        except OSError as e:
            raise GoogleAuthError(f"Unable to read Google token file: {e}") from e
    else:
        raise GoogleAuthError(
            "Google OAuth token not configured. Run `uv run python -m auth.google_auth` locally to sign in."
        )

    if not creds.has_scopes(required_scopes):
        raise GoogleAuthError(
            "Google OAuth token is missing required scopes. Re-run `uv run python -m auth.google_auth`."
        )

    if not creds.valid:
        if creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception as e:
                raise GoogleAuthError(
                    f"Google OAuth token refresh failed ({e}). Re-run `uv run python -m auth.google_auth`."
                ) from e
            if from_file:
                with open(TOKEN_PATH, "w", encoding="utf-8") as f:
                    f.write(creds.to_json())
        else:
            raise GoogleAuthError(
                "Google OAuth token is invalid or lacks a refresh token. Re-run `uv run python -m auth.google_auth`."
            )

    return creds


def setup_google_credentials_cli(scopes: list[str] | None = None) -> Credentials:
    """Interactive CLI-only OAuth setup flow (never called inside server request handlers)."""
    target_scopes = list(scopes) if scopes else list(SCOPES)
    if not os.path.exists(CREDS_PATH):
        raise GoogleAuthError(f"{CREDS_PATH} not found. Download OAuth Desktop credentials from Google Cloud Console.")
    flow = InstalledAppFlow.from_client_secrets_file(CREDS_PATH, target_scopes)
    creds = flow.run_local_server(port=0)
    with open(TOKEN_PATH, "w", encoding="utf-8") as f:
        f.write(creds.to_json())
    return creds


if __name__ == "__main__":
    setup_google_credentials_cli()
    print(f"Google OAuth token saved to {TOKEN_PATH}")
