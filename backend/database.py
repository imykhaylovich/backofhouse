from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from dotenv import load_dotenv
import os

load_dotenv()

DB_URL = os.getenv("DB_URL")

engine = create_engine(DB_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Connect to MySQL on Aiven using DB_URL (with SSL via ca.pem)
# SessionLocal: hands out a new database session
# Base: every model inherits from this so SQLAlchemy knows it's a table
# get_db: gives each request its own session and always closes it after