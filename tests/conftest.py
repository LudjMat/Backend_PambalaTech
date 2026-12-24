import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture(scope="session")
def db_available() -> bool:
    """True only when DATABASE_URL is set AND the database answers SELECT 1."""
    from app.core.database import check_database_connection

    return check_database_connection()
