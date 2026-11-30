"""« Polices aimées » : favoris personnels de familles (`/api/font-families/…/like`)."""

import pytest
import pytest_asyncio
from httpx import AsyncClient

from backend.database import get_db
from backend.main import app
from tests.backend.conftest import AUTH_HEADERS, build_ttf, seed_session

MEMBER_TOKEN = "test-member-session-token-00000000000000000"
MEMBER_HEADERS = {"Authorization": f"Bearer {MEMBER_TOKEN}"}


async def _upload(client: AsyncClient, data: bytes, name: str) -> None:
    resp = await client.post(
        "/api/fonts/upload",
        headers=AUTH_HEADERS,
        files=[("files", (name, data, "font/ttf"))],
    )
    assert resp.status_code == 200, resp.text


async def _families(client: AsyncClient, headers: dict, **params: str) -> dict:
    resp = await client.get("/api/font-families", headers=headers, params=params)
    assert resp.status_code == 200, resp.text
    return {f["name"]: f for f in resp.json()["items"]}


async def _counts(client: AsyncClient, headers: dict) -> dict:
    resp = await client.get("/api/font-families/counts", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest_asyncio.fixture
async def library(api_client: AsyncClient) -> AsyncClient:
    """Deux familles et un second compte (membre)."""
    await _upload(api_client, build_ttf(family="Acme Grotesk"), "acme.ttf")
    await _upload(api_client, build_ttf(family="Code Mono", monospace=True), "c.ttf")
    async for db in app.dependency_overrides[get_db]():
        await seed_session(db, MEMBER_TOKEN, email="member@example.com", role="member")
    return api_client


@pytest.mark.asyncio
async def test_like_is_personal_and_filters_the_list(library: AsyncClient) -> None:
    acme = (await _families(library, AUTH_HEADERS))["Acme Grotesk"]
    assert acme["isLiked"] is False

    resp = await library.put(
        f"/api/font-families/{acme['id']}/like", headers=AUTH_HEADERS
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"familyId": acme["id"], "liked": True}

    # Aimer deux fois ne crée pas de doublon.
    resp = await library.put(
        f"/api/font-families/{acme['id']}/like", headers=AUTH_HEADERS
    )
    assert resp.status_code == 200

    mine = await _families(library, AUTH_HEADERS)
    assert mine["Acme Grotesk"]["isLiked"] is True
    assert mine["Code Mono"]["isLiked"] is False
    assert list(await _families(library, AUTH_HEADERS, liked="true")) == [
        "Acme Grotesk"
    ]
    assert (await _counts(library, AUTH_HEADERS))["liked"] == 1

    detail = await library.get(f"/api/font-families/{acme['id']}", headers=AUTH_HEADERS)
    assert detail.json()["isLiked"] is True

    # L'autre compte ne voit rien de mes favoris.
    theirs = await _families(library, MEMBER_HEADERS)
    assert theirs["Acme Grotesk"]["isLiked"] is False
    assert await _families(library, MEMBER_HEADERS, liked="true") == {}
    assert (await _counts(library, MEMBER_HEADERS))["liked"] == 0


@pytest.mark.asyncio
async def test_unlike(library: AsyncClient) -> None:
    acme = (await _families(library, AUTH_HEADERS))["Acme Grotesk"]
    await library.put(f"/api/font-families/{acme['id']}/like", headers=AUTH_HEADERS)

    resp = await library.delete(
        f"/api/font-families/{acme['id']}/like", headers=AUTH_HEADERS
    )
    assert resp.status_code == 200
    assert resp.json()["liked"] is False
    assert await _families(library, AUTH_HEADERS, liked="true") == {}
    assert (await _counts(library, AUTH_HEADERS))["liked"] == 0

    # Retirer un favori absent ne fait rien.
    resp = await library.delete(
        f"/api/font-families/{acme['id']}/like", headers=AUTH_HEADERS
    )
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_like_survives_regroup(library: AsyncClient) -> None:
    """Le favori suit le slug : le recalcul des familles (nouveaux ids) le garde."""
    acme = (await _families(library, AUTH_HEADERS))["Acme Grotesk"]
    await library.put(f"/api/font-families/{acme['id']}/like", headers=AUTH_HEADERS)

    resp = await library.post("/api/font-families/regroup", headers=AUTH_HEADERS)
    assert resp.status_code == 200, resp.text

    after = (await _families(library, AUTH_HEADERS))["Acme Grotesk"]
    assert after["id"] != acme["id"]
    assert after["isLiked"] is True


@pytest.mark.asyncio
async def test_like_follows_rename(library: AsyncClient) -> None:
    acme = (await _families(library, AUTH_HEADERS))["Acme Grotesk"]
    await library.put(f"/api/font-families/{acme['id']}/like", headers=AUTH_HEADERS)

    resp = await library.patch(
        f"/api/font-families/{acme['id']}",
        headers=AUTH_HEADERS,
        json={"name": "Acme Sans"},
    )
    assert resp.status_code == 200, resp.text

    assert (await _families(library, AUTH_HEADERS))["Acme Sans"]["isLiked"] is True


@pytest.mark.asyncio
async def test_like_unknown_family_is_404(library: AsyncClient) -> None:
    resp = await library.put(
        "/api/font-families/00000000-0000-0000-0000-000000000000/like",
        headers=AUTH_HEADERS,
    )
    assert resp.status_code == 404
