"""Aperçus légers de la liste (`backend.services.preview_light`)."""

import asyncio
import io

import pytest
from fontTools.ttLib import TTFont
from httpx import AsyncClient

from backend.config import settings
from backend.services import preview_light
from backend.services.preview_light import LightState, build_light_preview
from tests.backend.conftest import AUTH_HEADERS, build_ttf

# 600 idéogrammes CJK : la version légère doit les retirer.
_CJK = list(range(0x4E00, 0x4E00 + 600))


@pytest.fixture(autouse=True)
def _cache_dir(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "preview_cache_path", str(tmp_path / "cache"))
    preview_light._in_flight.clear()
    preview_light._semaphore = None


def test_light_preview_keeps_latin_and_drops_the_rest() -> None:
    source = build_ttf(extra_codepoints=_CJK)
    light = build_light_preview(source)

    assert light is not None
    assert light[:4] == b"wOF2"
    assert len(light) < len(source)
    cmap = TTFont(io.BytesIO(light)).getBestCmap()
    assert ord("A") in cmap and ord("z") in cmap
    assert 0x4E00 not in cmap


def test_malformed_font_gives_no_light_preview() -> None:
    assert build_light_preview(b"definitely not a font") is None


def test_font_without_enough_coverage_keeps_full_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(preview_light, "MIN_COVERED_CODEPOINTS", 10_000)
    assert build_light_preview(build_ttf()) is None


async def _upload(client: AsyncClient, data: bytes) -> dict:
    resp = await client.post(
        "/api/fonts/upload",
        headers=AUTH_HEADERS,
        files=[("files", ("Light.ttf", data, "font/ttf"))],
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["imported"][0]


async def _wait_in_flight() -> None:
    for task in list(preview_light._in_flight.values()):
        await task
    await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_endpoint_serves_full_file_then_light_version(
    api_client: AsyncClient,
) -> None:
    source = build_ttf(family="Light Sans", extra_codepoints=_CJK)
    font = await _upload(api_client, source)
    url = f"/api/fonts/{font['id']}/preview-light"

    first = await api_client.get(url, headers=AUTH_HEADERS)
    assert first.status_code == 200
    # Pas encore prête : fichier complet, jamais mis en cache par le navigateur.
    assert first.content == source
    assert first.headers["cache-control"] == "no-store"

    await _wait_in_flight()

    second = await api_client.get(url, headers=AUTH_HEADERS)
    assert second.status_code == 200
    assert second.headers["content-type"] == "font/woff2"
    assert "immutable" in second.headers["cache-control"]
    assert len(second.content) < len(source)


@pytest.mark.asyncio
async def test_endpoint_marks_unsuitable_font_as_full(
    api_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(preview_light, "MIN_COVERED_CODEPOINTS", 10_000)
    source = build_ttf(family="Symbols")
    font = await _upload(api_client, source)
    url = f"/api/fonts/{font['id']}/preview-light"

    await api_client.get(url, headers=AUTH_HEADERS)
    await _wait_in_flight()
    resp = await api_client.get(url, headers=AUTH_HEADERS)

    assert resp.content == source
    # Réponse définitive : le navigateur peut la garder.
    assert "immutable" in resp.headers["cache-control"]
    assert preview_light.lookup(font["fileHash"]) is LightState.FULL


@pytest.mark.asyncio
async def test_endpoint_requires_auth(api_client: AsyncClient) -> None:
    font = await _upload(api_client, build_ttf(family="Private"))
    resp = await api_client.get(f"/api/fonts/{font['id']}/preview-light")
    assert resp.status_code == 401
