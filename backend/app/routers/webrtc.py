"""WebRTC signaling endpoint (guide §3.2 north boundary).

A single WHEP-style offer/answer exchange: the browser POSTs its SDP offer,
the backend attaches the video track and returns its SDP answer. Any
authenticated operator may view video — both the pilot (Command View) and
observers watch the same feed — so this requires a valid session but no
particular role.

The media itself lives in app/webrtc_video.py.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth import get_current_user
from app.webrtc_video import handle_offer

router = APIRouter(prefix="/api/webrtc")


class SdpOffer(BaseModel):
    sdp: str
    type: str


class SdpAnswer(BaseModel):
    sdp: str
    type: str


@router.post("/offer", response_model=SdpAnswer, dependencies=[Depends(get_current_user)])
async def offer(body: SdpOffer) -> SdpAnswer:
    answer = await handle_offer(body.sdp, body.type)
    return SdpAnswer(sdp=answer.sdp, type=answer.type)
