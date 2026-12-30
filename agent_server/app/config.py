# Settings from the environment. A missing one stops the server at start-up, not in the middle of a login.
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).parent.parent.parent
load_dotenv(ROOT / "vault" / "agent.env")   # secrets
load_dotenv(ROOT / "config" / "agent.env")  # settings that are not secret

APP_ID = os.environ["APP_ID"]                # how Leash knows this app
LEASH_URL = os.environ["LEASH_URL"]          # where the browser goes to log in
RETURN_URL = os.environ["RETURN_URL"]        # where Leash sends it back; must match Leash's record exactly
LEASH_ENV = os.environ["LEASH_ENV"]          # "test" or "prod"; a test request is refused by prod
APP_KEY_VERSION = os.environ["APP_KEY_VERSION"]  # which of our keys signs
