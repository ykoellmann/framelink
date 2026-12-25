"""Is anyone at home? Asks a FritzBox (TR-064) whether one of the configured phones is in the network."""
from __future__ import annotations

import logging
import re
import time

import httpx

from .config import PresenceConfig

log = logging.getLogger(__name__)

_SERVICE = "urn:dslforum-org:service:Hosts:1"
_BODY = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
         's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body><u:GetSpecificHostEntry xmlns:u="' + _SERVICE +
         '"><NewMACAddress>{}</NewMACAddress></u:GetSpecificHostEntry></s:Body></s:Envelope>')


def anyone_home(cfg: PresenceConfig) -> bool | None:
    """True/False as the router says, None if it cannot tell (unreachable, wrong login, unknown address)."""
    unknown = False
    try:
        with httpx.Client(auth=httpx.DigestAuth(cfg.user, cfg.password), timeout=5, trust_env=False) as client:
            for mac in cfg.macs:
                r = client.post(f"http://{cfg.router}:49000/upnp/control/hosts", content=_BODY.format(mac),
                                headers={"Content-Type": 'text/xml; charset="utf-8"',
                                         "SOAPAction": f"{_SERVICE}#GetSpecificHostEntry"})
                active = re.search(r"<NewActive>([01])</NewActive>", r.text) if r.status_code == 200 else None
                if active and active.group(1) == "1":
                    return True
                if not active:
                    unknown = True
                    log.warning("Router gave no answer for %s (HTTP %s)", mac, r.status_code)
    except httpx.HTTPError as e:
        log.warning("Router not reachable: %s", e)
        return None
    return None if unknown or not cfg.macs else False


class Presence:
    """Away only after the router has said "nobody" for away_minutes; without an answer the schedule alone decides."""

    def __init__(self) -> None:
        self.away = False
        self.last_seen = time.monotonic()

    def update(self, cfg: PresenceConfig, now: float) -> None:
        if not cfg.enabled or anyone_home(cfg) is not False:
            self.last_seen, self.away = now, False
        else:
            self.away = now - self.last_seen >= cfg.away_minutes * 60
