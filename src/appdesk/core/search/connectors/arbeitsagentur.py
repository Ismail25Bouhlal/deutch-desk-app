"""Arbeitsagentur API connector."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Sequence

import httpx

from appdesk.core.search.connectors.base import BaseConnector, ConnectorAuthResult
from appdesk.core.search.location import compose_location, infer_german_zone
from appdesk.schemas import JobListing

TOKEN_URL = "https://rest.arbeitsagentur.de/oauth/gettoken_cc"
SEARCH_URL = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v4/jobs"
MAX_RESULTS = 20


class ArbeitsagenturConnector(BaseConnector):
    slug = "arbeitsagentur"
    display_name = "Bundesagentur für Arbeit"

    async def search(self, keyword: str) -> Sequence[JobListing]:
        token, client_id = await self._ensure_token()
        if not token:
            return []

        params = {
            "page": 1,
            "size": MAX_RESULTS,
            "angebotsart": "ARBEIT",
            "was": keyword,
            "wo": "Deutschland",
        }
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "X-Request-Source": "PC",
        }
        if client_id:
            headers["X-API-Key"] = client_id

        listings: list[JobListing] = []
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.get(SEARCH_URL, params=params, headers=headers)
                response.raise_for_status()
        except httpx.HTTPError:
            return listings

        data = response.json()
        for item in data.get("stellenangebote", []):
            listing = self._to_listing(item, keyword)
            if listing:
                listings.append(listing)
        return listings

    async def authenticate(
        self,
        *,
        context,
        credentials: dict[str, str],
    ) -> ConnectorAuthResult:
        client_id = credentials.get("username", "").strip()
        client_secret = credentials.get("password", "").strip()
        if not client_id or not client_secret:
            return ConnectorAuthResult.failed(message="Client ID and client secret are required.")

        token_pair = await self._fetch_token(client_id, client_secret)
        if token_pair is None:
            return ConnectorAuthResult.failed(message="Arbeitsagentur API authentication failed.")

        access_token, expires_at = token_pair
        profile = f"Client {client_id[-4:]}" if len(client_id) >= 4 else client_id
        return ConnectorAuthResult.ok(
            profile_name=profile,
            session_state={
                "access_token": access_token,
                "expires_at": expires_at,
                "client_id": client_id,
            },
        )

    async def _ensure_token(self) -> tuple[str | None, str | None]:
        creds = self._credentials()
        if not creds:
            return (None, None)

        client_id = creds.get("client_id") or creds.get("username")
        client_secret = creds.get("client_secret") or creds.get("password")
        if not client_id or not client_secret:
            return (None, None)

        session_state = creds.get("session_state") or {}
        token = session_state.get("access_token")
        expires_at = session_state.get("expires_at")
        if token and expires_at and self._token_valid(expires_at):
            return (token, client_id)

        token_pair = await self._fetch_token(client_id, client_secret)
        if token_pair is None:
            return (None, None)
        access_token, new_expiry = token_pair
        if self.context:
            updated = dict(creds)
            updated["client_id"] = client_id
            updated["client_secret"] = client_secret
            updated["session_state"] = {
                "access_token": access_token,
                "expires_at": new_expiry,
            }
            self.context.credentials.set(self.slug, updated)
        return (access_token, client_id)

    async def _fetch_token(self, client_id: str, client_secret: str) -> tuple[str, str] | None:
        payload = {
            "client_id": client_id,
            "client_secret": client_secret,
            "grant_type": "client_credentials",
        }
        headers = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.post(TOKEN_URL, data=payload, headers=headers)
                response.raise_for_status()
        except httpx.HTTPError:
            return None

        data = response.json()
        token = data.get("access_token")
        expires_in = data.get("expires_in", 0)
        if not token:
            return None
        expires_at = (datetime.utcnow() + timedelta(seconds=max(int(expires_in), 0) - 60)).isoformat()
        return token, expires_at

    def _credentials(self) -> dict[str, Any] | None:
        if not self.context:
            return None
        return self.context.credentials.get(self.slug)

    def _token_valid(self, expires_at: str) -> bool:
        try:
            expires = datetime.fromisoformat(expires_at)
        except ValueError:
            return False
        return expires > datetime.utcnow() + timedelta(seconds=60)

    def _to_listing(self, item: dict[str, Any], keyword: str) -> JobListing | None:
        title = item.get("titel") or item.get("bezeichnung") or item.get("beruf");
        if not title:
            return None
        job_id = item.get("hashId") or item.get("refnr") or item.get("kennzeichen") or title
        company = (
            item.get("arbeitgeber")
            or (item.get("arbeitgeberHash", {}) or {}).get("name")
            or "Bundesagentur für Arbeit"
        )
        arbeitsort = self._resolve_location(item)
        raw_location = arbeitsort.get("label")
        zone, is_german = infer_german_zone(
            raw_location or arbeitsort.get("bundesland") or arbeitsort.get("land")
        )
        if not is_german:
            land = arbeitsort.get("land")
            if not land or "deutsch" not in land.lower():
                return None
            zone = zone or arbeitsort.get("bundesland")

        location = compose_location(raw_location, zone)
        snippet = item.get("stellenbeschreibung") or item.get("taetigkeitsbeschreibung")
        apply_url = item.get("externeUrl") or item.get("stellenangebotUrl")
        requirements = self._build_requirements(item)

        return JobListing(
            id=str(job_id),
            title=title,
            company=company,
            location=location,
            description=snippet,
            requirements=requirements,
            source=self.slug,
            apply_url=apply_url,
            metadata={
                "zone": zone or arbeitsort.get("bundesland") or "Deutschland",
                "raw_location": raw_location,
                "refnr": item.get("refnr") or item.get("hashId"),
                "keyword": keyword,
            },
        )

    def _resolve_location(self, item: dict[str, Any]) -> dict[str, Any]:
        arbeitsort = item.get("arbeitsort") or {}
        if not arbeitsort and item.get("arbeitsorte"):
            arbeitsort = item["arbeitsorte"][0] or {}
        ort = arbeitsort.get("ort") or arbeitsort.get("ortsbezeichnung")
        plz = arbeitsort.get("plz")
        land = arbeitsort.get("land")
        bundesland = arbeitsort.get("region") or arbeitsort.get("bundesland")
        label_parts = [part for part in (ort, plz, land) if part]
        return {
            "label": ", ".join(label_parts) if label_parts else ort,
            "land": land,
            "bundesland": bundesland,
        }

    def _build_requirements(self, item: dict[str, Any]) -> list[str]:
        requirements: list[str] = []
        suchbegriffe = item.get("fachlicherZusatztext")
        if isinstance(suchbegriffe, str):
            requirements.extend([seg.strip() for seg in suchbegriffe.split(";") if seg.strip()])
        skills = item.get("fertigkeiten") or []
        for skill in skills:
            name = skill.get("bezeichnung") or skill.get("name")
            if name:
                requirements.append(name)
        return requirements[:8]