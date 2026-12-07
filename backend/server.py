import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, APIRouter
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
import os
import logging
from pathlib import Path


ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
from lib.db import client, db, ensure_indexes
from fastapi import Depends
from lib.auth import require_auth, require_admin
from lib.desk import scheduler_loop
from lib.producer import scheduler_loop as weekly_scheduler_loop
from routers.auth import router as auth_router
from routers.setup import router as setup_router
from routers.briefings import router as briefings_router
from routers.episodes import router as episodes_router
from routers.settings import router as settings_router
from routers.users import router as users_router
from routers.public import router as public_router
from routers.publish import router as publish_router
from routers.submissions import router as submissions_router
from routers.data_io import router as data_io_router
from routers.version import router as version_router
from routers.backups import router as backups_router
from routers.site_store import router as site_store_router
from routers.intake import router as intake_router
from lib.intake import scheduler_loop as intake_scheduler_loop
from lib.backup import scheduler_loop as backup_scheduler_loop


# Startup runs before the yield, shutdown after it. Add your own setup/teardown here.
@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.index_task = asyncio.create_task(ensure_indexes())  # background: a big index build must not block boot
    app.state.scheduler_task = asyncio.create_task(scheduler_loop())  # daily edition (gated by runs_enabled)
    app.state.weekly_task = asyncio.create_task(weekly_scheduler_loop())  # Friday 2:00 PM ET WVEdTalk episode
    app.state.intake_task = asyncio.create_task(intake_scheduler_loop())  # public sign-up/tip/unsubscribe queue (D1)
    app.state.backup_task = asyncio.create_task(backup_scheduler_loop())  # S3 backups (gated by Settings → Backups)
    yield
    app.state.backup_task.cancel()
    app.state.intake_task.cancel()
    app.state.scheduler_task.cancel()
    app.state.weekly_task.cancel()
    client.close()


# Create the main app without a prefix
app = FastAPI(lifespan=lifespan)

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")


# Health/readiness probe — the only open, non-auth route besides /api/auth/*.
@api_router.get("/")
async def root():
    return {"message": "WV Education News Desk API"}

# Auth routes are open; everything else requires the shared passcode (cookie or header).
api_router.include_router(auth_router)
api_router.include_router(setup_router)  # open first-run setup (each route is one-shot)
api_router.include_router(public_router)  # open: newsletter sign-up/unsubscribe + reader tips (each guarded: tokens, honeypot, throttle)
api_router.include_router(publish_router)  # open, but token-validated (read-only publish token for the website build)
_guard = [Depends(require_auth)]
api_router.include_router(briefings_router, dependencies=_guard)
api_router.include_router(settings_router, dependencies=_guard)
api_router.include_router(version_router, dependencies=_guard)
api_router.include_router(episodes_router, dependencies=_guard)
api_router.include_router(submissions_router, dependencies=_guard)
api_router.include_router(users_router, dependencies=[Depends(require_admin)])
api_router.include_router(backups_router, dependencies=[Depends(require_admin)])  # S3-compatible backups, admin-only
api_router.include_router(intake_router, dependencies=[Depends(require_admin)])  # D1 intake queue settings, admin-only
api_router.include_router(site_store_router, dependencies=[Depends(require_admin)])  # private website briefing storage, admin-only
api_router.include_router(data_io_router, dependencies=[Depends(require_admin)])  # full DB export/import, admin-only

# Include the router in the main app
app.include_router(api_router)

# CORS: never combine a wildcard origin with credentials (browsers reject it and it
# would leak the session cookie). Only enable credentials when explicit origins are set.
_cors_origins = [o.strip() for o in os.environ.get('CORS_ORIGINS', '').split(',') if o.strip()]
_wildcard = (not _cors_origins) or ('*' in _cors_origins)
app.add_middleware(
    CORSMiddleware,
    allow_credentials=not _wildcard,
    allow_origins=["*"] if _wildcard else _cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)
