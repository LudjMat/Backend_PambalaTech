import os
import sys

# Configurar DATABASE_URL para testes via variável de ambiente
from app.core.config import settings
from sqlalchemy import make_url

test_url = make_url(settings.DATABASE_URL).set(database="pambalatech_test").render_as_string(hide_password=False)
os.environ["DATABASE_URL"] = test_url

# Reimportar settings para pegar o novo valor
import importlib
import app.core.config
importlib.reload(app.core.config)
from app.core.config import settings as test_settings

# Importar e executar alembic
from alembic import command
from alembic.config import Config

cfg = Config()
cfg.set_main_option("script_location", "migrations")

try:
    command.upgrade(cfg, "head")
    print("Migration 0004 aplicada com sucesso em pambalatech_test")
finally:
    # Restaurar URL original
    os.environ["DATABASE_URL"] = settings.DATABASE_URL
