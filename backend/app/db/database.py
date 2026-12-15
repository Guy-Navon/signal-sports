import os
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import sessionmaker, Session
from app.db.orm_models import Base

# Read DATABASE_URL at import time so tests can set it via os.environ before importing.
DATABASE_URL: str = os.environ.get("DATABASE_URL", "sqlite:///./data/signal_sports.db")

# DEPLOY_ENV=dev must never open a production database (#265). Checked here, at
# engine creation, so every script and tool is covered — not just the API and
# the worker. A no-op in local and hosted modes.
from app.core.deploy_mode import assert_database_allowed  # noqa: E402

assert_database_allowed(DATABASE_URL)

engine = create_engine(
    DATABASE_URL,
    # M7 topology (#147/#155): TWO writer processes (API + scheduler worker)
    # plus the lease-heartbeat thread share this SQLite file. The driver-level
    # busy timeout makes a writer WAIT for the lock instead of failing with
    # "database is locked" — the Phase-B acceptance run caught exactly that
    # failure mid-cycle with the sqlite3 default (5s) under ollama-paced load.
    connect_args={"check_same_thread": False, "timeout": 30},
)


@event.listens_for(engine, "connect")
def _configure_sqlite(dbapi_connection, connection_record) -> None:
    if not DATABASE_URL.startswith("sqlite"):
        return
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    # WAL is the canonical journal mode for single-node multi-process SQLite:
    # readers never block the writer and vice versa, which removes the routine
    # SQLITE_BUSY class for this topology. Persistent side effect, documented
    # in docs/SCHEDULER.md: the database gains -wal/-shm sidecar files, and
    # FILE-COPY BACKUPS MUST CHECKPOINT FIRST (PRAGMA wal_checkpoint(FULL))
    # or use the sqlite3 backup API — a bare copy of the .db can miss the
    # most recent writes still living in the -wal file.
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=30000")
    cursor.close()

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


def _apply_migrations(eng) -> None:
    """Add new nullable columns to existing tables without recreating them."""
    migrations = [
        ("articles", "subtitle",                  "TEXT"),
        ("articles", "classified_by",            "TEXT DEFAULT 'rules'"),
        ("articles", "classification_provider",   "TEXT"),
        ("articles", "classification_reason",     "TEXT"),
        ("articles", "classification_confidence", "REAL"),
        ("articles", "event_certainty",           "TEXT DEFAULT 'confirmed'"),
        # ArticleFacts (issue #28) — same soft-migration pattern as PR 11.
        ("articles", "primary_competition",       "TEXT"),
        ("articles", "article_competitions",      "JSON"),
        ("articles", "entity_ids",                "JSON"),
        ("articles", "classification_trace",      "JSON"),
        ("articles", "taxonomy_version",          "INTEGER"),
        # LLM dependency metrics (issue #31) — same soft-migration pattern.
        ("ingestion_runs", "metrics",             "JSON"),
        # ProfileV2 affinity model (issue #32).
        ("profiles", "profile_v2",                "JSON"),
        # Feedback learning (issue #34).
        ("feedback_events", "context",            "JSON"),
        ("feedback_events", "retracted",          "INTEGER DEFAULT 0"),
        # Explicit interests stage (issue #77).
        ("users", "interests_completed_at",       "TEXT"),
        # Email ownership verification (Slice A): NULL = never proven.
        ("users", "email_verified_at",            "TEXT"),
        ("users", "email_verified_method",        "TEXT"),
        # Owner approval of self-service signups (#653): NULL = approved.
        ("users", "approval_status",              "TEXT"),
        ("users", "approval_decided_at",          "TEXT"),
        ("users", "approval_decided_by",          "TEXT"),
        # Account-bound Google attempts (#331).
        ("oauth_pending", "user_id",              "TEXT"),
        ("oauth_pending", "session_hash",         "TEXT"),
        # Third-party Google registration (#329).
        ("oauth_pending", "registration_token_hash", "TEXT"),
        # Validated story anchors (issue #141) — persisted at ingestion; pair eval reads only.
        ("articles", "story_anchors",             "JSON"),
        ("articles", "anchor_validator_version",  "TEXT"),
        # Timestamp provenance audit (M8-4, #174).
        ("articles", "published_at_meta",         "JSON"),
        # Parent orchestration cycle for per-source run rows (M7-1, #147).
        # CAUGHT BY THE #155 PHASE-B ACCEPTANCE RUN: the ORM column existed but
        # this soft-migration entry was missing, so the LIVE database (whose
        # table predates M7) rejected the insert mid-cycle. Tests create fresh
        # schemas via create_all and can never catch a missing ALTER — the
        # migration-coverage regression test in test_orchestration_147.py now
        # locks this class.
        ("ingestion_runs", "cycle_id",            "TEXT"),
    ]
    with eng.connect() as conn:
        if eng.dialect.name == "sqlite":
            # API and worker may start together: serialize inspection + ALTER.
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        # Inspect existing columns instead of treating every database error as
        # "already exists". Lock, permission and SQL failures must stop startup.
        columns = {}
        for table, col, col_type in migrations:
            if table not in columns:
                columns[table] = {c["name"] for c in inspect(conn).get_columns(table)}
            if col in columns[table]:
                continue
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}"))
            columns[table].add(col)
        # Additive, idempotent indexes for databases created before the ORM
        # declared them (AUDIT_REPORT M3). Names match SQLAlchemy's index=True.
        for name, table, col in _SOFT_INDEXES:
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({col})"))
        conn.commit()


# (index name, table, column). The freshness prefilter, the clustering
# candidate window and cluster-membership hydration filter on these columns.
_SOFT_INDEXES = [
    ("ix_articles_published_at", "articles", "published_at"),
    ("ix_articles_cluster_id",   "articles", "cluster_id"),
]


def init_db() -> None:
    """Create all tables if they do not exist, then apply soft migrations."""
    Base.metadata.create_all(bind=engine)
    _apply_migrations(engine)


def get_session():
    """FastAPI dependency: yields a SQLAlchemy session, closes on exit."""
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()
