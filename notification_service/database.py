from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from notification_service.config import DATABASE_URL


engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()


def init_db():
    # Import models so their tables are registered on Base.metadata
    from notification_service import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
