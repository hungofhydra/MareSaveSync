"""Google OAuth client built into Mare Save Sync.

Copy .env_example to .env (not committed — see .gitignore) and fill in your own "Desktop app" OAuth client:

    GOOGLE_CLIENT_ID=1234567890-abc123.apps.googleusercontent.com
    GOOGLE_CLIENT_SECRET=GOCSPX-...

build_exe.bat builds .env into the exe. See README → "Google sign-in setup".
Real environment variables win over .env; a .env next to the exe also works (see buildenv.py).
Without any of these, users can still load a credentials.json in Settings.
"""
from __future__ import annotations

from ..buildenv import setting

CLIENT_ID = setting("GOOGLE_CLIENT_ID")
CLIENT_SECRET = setting("GOOGLE_CLIENT_SECRET")
