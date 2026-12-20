import uuid
from datetime import datetime
from uuid import UUID

from geoalchemy2 import Geometry
from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Float, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.db import Base


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    # annotation uses `UUID` (not `uuid.UUID`): the class attr name `uuid`
    # shadows the module after the RHS is stored (CPython evaluates value
    # before annotation), which would raise AttributeError at class creation.
    uuid: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_uuid: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class Tile(Base):
    __tablename__ = "tiles"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    bbox = mapped_column(Geometry("POLYGON", srid=4326), nullable=False)
    embedding = mapped_column(Vector(512), nullable=False)
    thumb_path: Mapped[str] = mapped_column(String(512), nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

class Telemetry(Base):
    __tablename__ = "telemetry"
    buoy_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)

class AnalysisRegionYear(Base):
    """Per-region per-year land-analysis stats (Plan 2).

    Columns/types/PK mirror fixtures/land-analysis/seed.sql exactly — the
    DDL-drift gate is tests/test_analysis_seed.py::test_model_matches_shipped_seed_ddl.
    init_db's create_all coexists with the seed (create_all skips the table
    when the seed already created it, and vice versa: IF NOT EXISTS).
    """
    __tablename__ = "analysis_region_year"
    region_id: Mapped[str] = mapped_column(Text, primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    region_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    mean_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    built_mean_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    green_mean_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    anomaly_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    warming_rate_c_per_yr: Mapped[float | None] = mapped_column(Float, nullable=True)
