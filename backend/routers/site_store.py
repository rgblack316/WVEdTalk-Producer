"""Website briefing storage routes — mounted under /api behind require_admin in server.py."""

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from lib import site_store

router = APIRouter(tags=["site-store"])


class ConfigPatch(BaseModel):
    enabled: Optional[bool] = None
    bucket: Optional[str] = None
    prefix: Optional[str] = None
    endpoint_url: Optional[str] = None
    region: Optional[str] = None
    access_key_id: Optional[str] = None
    secret_access_key: Optional[str] = None


@router.get("/site-store/config")
async def get_config():
    return await site_store.public_config()


@router.post("/site-store/config")
async def set_config(body: ConfigPatch):
    try:
        await site_store.save_config(body.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return await site_store.public_config()


@router.post("/site-store/test")
async def test():
    return await site_store.test_connection()


@router.post("/site-store/publish")
async def publish_now():
    """Upload every complete briefing now (also how you seed a new bucket)."""
    result = await site_store.publish_all("manual")
    if not result["ok"]:
        raise HTTPException(status_code=502, detail=result["error"] or "Publishing failed")
    return result
