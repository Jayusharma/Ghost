# Settings from the environment. A missing one stops the server at start-up, not in the middle of a login.
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

APP_ID = os.environ["APP_ID"]                # how Leash knows this app
LEASH_URL = os.environ["LEASH_URL"]          # where the browser goes to log in
RETURN_URL = os.environ["RETURN_URL"]        # where Leash sends it back; must match Leash's record exactly
