"""Print the generated RLS SQL (UNEXECUTED against Postgres). Run from backend/: python ../infrastructure/database/generate_rls.py"""

from aurora.config import Settings
from aurora.main import create_app
from aurora.rls.generator import generate_script

if __name__ == "__main__":
    create_app(Settings(_env_file=None, env="test", database_url="sqlite://", strict_modules=False))  # loads all models
    from aurora.db import Base

    print(generate_script(Base.metadata).sql, end="")
