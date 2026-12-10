import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.database import Base, enable_sqlite_foreign_keys, get_db
from app.main import app

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture(autouse=True)
def _isolate_plugin_state(tmp_path, monkeypatch):
    """Point the persisted plugin state at a per-test temp file so plugin
    enable/disable + permission grants never touch the repo's data dir and never
    leak between tests. Runs before module-level autouse fixtures that build the
    plugin registry. The registry is reset afterwards so its cached state (and any
    bridged plugin nodes) don't bleed into the next test."""
    monkeypatch.setenv("CIAREN_PLUGIN_STATE_FILE", str(tmp_path / "plugin_state.json"))
    yield
    from app.plugins import reset_registry

    reset_registry()


@pytest.fixture
async def engine():
    # StaticPool keeps the same connection alive so the in-memory DB is shared
    # across all operations within a single test.
    _engine = create_async_engine(
        TEST_DB_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    # Mirror production: the app engine enforces SQLite foreign keys, so tests
    # must too — otherwise ondelete behavior (and FK violations) would go
    # untested.
    enable_sqlite_foreign_keys(_engine)
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield _engine
    await _engine.dispose()


@pytest.fixture
async def db_session(engine):
    factory = async_sessionmaker(bind=engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as session:
        yield session


@pytest.fixture
async def client(db_session, tmp_path, monkeypatch):
    # Point DATA_DIR at a per-test temp directory so file uploads are isolated
    # and cleaned up automatically after each test.
    from app.core.config import get_settings

    monkeypatch.setenv("CIAREN_DATA_DIR", str(tmp_path))
    # Pin ML off by default for API tests so gating behavior is deterministic
    # regardless of the product default (which is now true). ML tests opt in by
    # setting CIAREN_ML_ENABLED=true + clearing the settings cache.
    monkeypatch.setenv("CIAREN_ML_ENABLED", "false")
    get_settings.cache_clear()

    # ASGITransport does not send lifespan events, so create the data dirs manually.
    for subdir in ("uploads", "outputs", "previews"):
        (tmp_path / subdir).mkdir(parents=True, exist_ok=True)

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as c:
        yield c
    app.dependency_overrides.clear()
    get_settings.cache_clear()


@pytest.fixture
def structured_planner(monkeypatch):
    """Serve build turns with the structured fallback planners: no assistant model calls tools."""
    from dataclasses import replace

    from app.core.assistant_profiles import PROFILES

    for name, profile in PROFILES.items():
        monkeypatch.setitem(PROFILES, name, replace(profile, tools=()))


@pytest.fixture
async def isolated_requests(monkeypatch: pytest.MonkeyPatch, tmp_path):
    # Separate connections expose transaction visibility; the default in-memory
    # test fixture uses a single connection shared by all requests.
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'concurrent.db'}", connect_args={"timeout": 0.2})
    enable_sqlite_foreign_keys(engine)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def request_db():
        async with factory() as session:
            yield session

    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        monkeypatch.setitem(app.dependency_overrides, get_db, request_db)
        yield factory
    finally:
        await engine.dispose()
