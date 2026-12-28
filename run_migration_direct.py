import os
import sys

# Set DATABASE_URL environment variable before importing
from sqlalchemy import make_url
from app.core.config import settings

test_url = make_url(settings.DATABASE_URL).set(database="pambalatech_test").render_as_string(hide_password=False)
os.environ["DATABASE_URL"] = test_url

# Force reload of settings
if 'app.core.config' in sys.modules:
    del sys.modules['app.core.config']
if 'app.core' in sys.modules:
    del sys.modules['app.core']

from app.core.config import settings as test_settings
print(f"DATABASE_URL configured: {test_settings.DATABASE_URL[:30]}...")

# Now run alembic
from alembic import command
from alembic.config import Config

cfg = Config()
cfg.set_main_option("script_location", "migrations")

# Debug: show current version
try:
    command.current(cfg)
except Exception as e:
    print(f"Error getting current version: {e}")

# Upgrade
try:
    command.upgrade(cfg, "head")
    print("Migration 0004 aplicada com sucesso em pambalatech_test")
except Exception as e:
    print(f"Error during upgrade: {e}")
    raise
