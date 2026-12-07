"""Public intake queue settings — mounted under /api behind require_admin in server.py."""

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from lib import intake

router = APIRouter(tags=["intake"])


class ConfigPatch(BaseModel):
    enabled: Optional[bool] = None
    account_id: Optional[str] = None
    database_id: Optional[str] = None
    api_token: Optional[str] = None


@router.get("/intake/config")
async def get_config():
    return await intake.public_config()


@router.post("/intake/config")
async def set_config(body: ConfigPatch):
    try:
        await intake.save_config(body.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return await intake.public_config()


@router.post("/intake/test")
async def test():
    return await intake.test_connection()


@router.post("/intake/poll")
async def poll_now():
    result = await intake.poll_once("manual")
    if not result["ok"]:
        raise HTTPException(status_code=502, detail=result["error"] or "Import failed")
    return result
