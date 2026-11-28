"""Create and securely store a Gmail OAuth refresh token.

Run this script locally, approve the Google consent screen in the browser, and
the callback will write ``gmail_token.json``. The file is excluded by
``.gitignore`` and must never be committed.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow


SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("client_secret", type=Path)
    parser.add_argument("--output", type=Path, default=Path("gmail_token.json"))
    args = parser.parse_args()

    flow = InstalledAppFlow.from_client_secrets_file(str(args.client_secret), SCOPES)
    credentials = flow.run_local_server(
        host="127.0.0.1",
        port=0,
        open_browser=True,
        access_type="offline",
        prompt="consent",
        authorization_prompt_message="AUTHORIZATION_URL:\n{url}\n",
        success_message="Đã cấp quyền Gmail. Bạn có thể đóng tab này.",
    )

    payload = {
        "refresh_token": credentials.refresh_token,
        "token_uri": credentials.token_uri,
        "client_id": credentials.client_id,
        "scopes": list(credentials.scopes or SCOPES),
    }
    if not payload["refresh_token"]:
        raise RuntimeError("Google không trả refresh_token. Hãy thu hồi quyền cũ và chạy lại.")

    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"SAVED_REFRESH_TOKEN:{args.output.resolve()}", flush=True)


if __name__ == "__main__":
    main()
