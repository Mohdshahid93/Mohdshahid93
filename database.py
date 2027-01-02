def init_db():
    from models import Base as ModelsBase  # noqa: F401
    from sqlalchemy import text

    Base.metadata.create_all(bind=engine)
    if not DATABASE_URL.startswith("sqlite"):
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS account_status VARCHAR(32) DEFAULT 'active' NOT NULL"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS kyc_status VARCHAR(32) DEFAULT 'pending' NOT NULL"))
