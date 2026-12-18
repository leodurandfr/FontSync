"""Regroupement manuel des familles (« Manage › Familles »).

Ce qui compte : une décision de l'admin (fusion, déplacement, renommage)
**survit** au regroupement automatique — `/regroup`, import d'une nouvelle
graisse, réveil de corbeille — et aucune police ne se retrouve sans famille.
"""

import pytest
import pytest_asyncio
from httpx import AsyncClient

from backend.database import get_db
from backend.main import app
from backend.services.family_suggestions import family_base
from tests.backend.conftest import AUTH_HEADERS, build_ttf, seed_session

MEMBER_TOKEN = "test-member-session-token-11111111111111111"
MEMBER_HEADERS = {"Authorization": f"Bearer {MEMBER_TOKEN}"}

DIATYPE = "ABC Diatype Rounded Mono"
DIATYPE_VF = "ABC Diatype Rounded Mono Variable"


async def _upload(client: AsyncClient, data: bytes, name: str) -> dict:
    resp = await client.post(
        "/api/fonts/upload",
        headers=AUTH_HEADERS,
        files=[("files", (name, data, "font/ttf"))],
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["imported"][0]


async def _families(client: AsyncClient) -> dict[str, dict]:
    resp = await client.get(
        "/api/font-families", headers=AUTH_HEADERS, params={"per_page": 200}
    )
    assert resp.status_code == 200, resp.text
    return {f["name"]: f for f in resp.json()["items"] if f["styleCount"] > 0}


async def _detail(client: AsyncClient, family_id: str) -> dict:
    resp = await client.get(f"/api/font-families/{family_id}", headers=AUTH_HEADERS)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _merge(client: AsyncClient, ids: list[str], **extra: str) -> dict:
    resp = await client.post(
        "/api/font-families/merge",
        headers=AUTH_HEADERS,
        json={"familyIds": ids, **extra},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest_asyncio.fixture
async def diatype(api_client: AsyncClient) -> AsyncClient:
    """Le cas réel : les statiques et la variable donnent deux familles."""
    await _upload(api_client, build_ttf(family=DIATYPE), "regular.ttf")
    await _upload(
        api_client,
        build_ttf(family=DIATYPE, subfamily="Bold", weight_class=700),
        "bold.ttf",
    )
    await _upload(
        api_client,
        build_ttf(family=DIATYPE_VF, variable_axes=[("wght", 100, 400, 900)]),
        "variable.ttf",
    )
    return api_client


# ---------- Suggestions ----------


@pytest.mark.parametrize(
    ("name", "base", "rule"),
    [
        (DIATYPE_VF, DIATYPE, "variable"),
        ("InterVariable", "Inter", "variable"),
        ("Inter VF", "Inter", "variable"),
        ("Helvetica Bold", "Helvetica", "style"),
        ("Helvetica Extra Light Italic", "Helvetica", "style"),
        ("Roboto Condensed", "Roboto Condensed", None),
        ("Roboto Mono", "Roboto Mono", None),
        ("Black", "Black", None),
        ("Novar", "Novar", None),
    ],
)
def test_family_base(name: str, base: str, rule: str | None) -> None:
    assert family_base(name) == (base, rule)


@pytest.mark.asyncio
async def test_suggestion_finds_the_variable_and_can_be_dismissed(
    diatype: AsyncClient,
) -> None:
    await _upload(diatype, build_ttf(family="Roboto"), "roboto.ttf")
    await _upload(diatype, build_ttf(family="Roboto Condensed"), "robotoc.ttf")

    resp = await diatype.get("/api/font-families/suggestions", headers=AUTH_HEADERS)
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert len(items) == 1, items  # Roboto Condensed n'est pas proposée
    suggestion = items[0]
    assert suggestion["reason"] == "variable"
    assert suggestion["targetName"] == DIATYPE
    names = {f["name"]: f for f in suggestion["families"]}
    assert set(names) == {DIATYPE, DIATYPE_VF}
    assert names[DIATYPE_VF]["isVariable"] is True
    assert suggestion["targetFamilyId"] == names[DIATYPE]["id"]

    resp = await diatype.post(
        "/api/font-families/suggestions/dismiss",
        headers=AUTH_HEADERS,
        json={"key": suggestion["key"]},
    )
    assert resp.status_code == 204, resp.text
    resp = await diatype.get("/api/font-families/suggestions", headers=AUTH_HEADERS)
    assert resp.json()["items"] == []


@pytest.mark.asyncio
async def test_style_in_family_name_is_suggested(api_client: AsyncClient) -> None:
    await _upload(api_client, build_ttf(family="Old Grotesk"), "a.ttf")
    await _upload(
        api_client, build_ttf(family="Old Grotesk Bold", weight_class=700), "b.ttf"
    )
    resp = await api_client.get("/api/font-families/suggestions", headers=AUTH_HEADERS)
    [suggestion] = resp.json()["items"]
    assert suggestion["reason"] == "style"
    assert suggestion["targetName"] == "Old Grotesk"


# ---------- Fusion ----------


@pytest.mark.asyncio
async def test_merge_survives_regroup_new_weights_and_trash(
    diatype: AsyncClient,
) -> None:
    fams = await _families(diatype)
    result = await _merge(
        diatype,
        [fams[DIATYPE]["id"], fams[DIATYPE_VF]["id"]],
        targetFamilyId=fams[DIATYPE]["id"],
    )
    assert result["fontsMoved"] == 1
    merged_id = result["survivingFamilyId"]

    fams = await _families(diatype)
    assert list(fams) == [DIATYPE]
    assert fams[DIATYPE]["styleCount"] == 3
    assert fams[DIATYPE]["isAutoGrouped"] is False

    # Le regroupement automatique ne défait plus la fusion (B-23 a).
    resp = await diatype.post("/api/font-families/regroup", headers=AUTH_HEADERS)
    assert resp.status_code == 200, resp.text
    fams = await _families(diatype)
    assert list(fams) == [DIATYPE]
    assert fams[DIATYPE]["id"] == merged_id
    assert fams[DIATYPE]["styleCount"] == 3

    # Une nouvelle police du nom absorbé rejoint la famille fusionnée.
    italic = await _upload(
        diatype,
        build_ttf(
            family=DIATYPE_VF,
            subfamily="Italic",
            italic=True,
            variable_axes=[("wght", 100, 400, 900)],
        ),
        "variable-italic.ttf",
    )
    fams = await _families(diatype)
    assert list(fams) == [DIATYPE]
    assert fams[DIATYPE]["styleCount"] == 4

    # Corbeille puis restauration : la police revient à sa place.
    resp = await diatype.delete(f"/api/fonts/{italic['id']}", headers=AUTH_HEADERS)
    assert resp.status_code == 204
    resp = await diatype.post(
        f"/api/fonts/{italic['id']}/restore", headers=AUTH_HEADERS
    )
    assert resp.status_code == 200, resp.text
    detail = await _detail(diatype, merged_id)
    assert italic["id"] in {m["fontId"] for m in detail["members"]}


@pytest.mark.asyncio
async def test_merge_with_a_new_name_keeps_old_names(diatype: AsyncClient) -> None:
    fams = await _families(diatype)
    result = await _merge(
        diatype,
        [fams[DIATYPE]["id"], fams[DIATYPE_VF]["id"]],
        name="Diatype Rounded Mono",
    )
    fams = await _families(diatype)
    assert list(fams) == ["Diatype Rounded Mono"]

    await _upload(
        diatype,
        build_ttf(family=DIATYPE, subfamily="Light", weight_class=300),
        "light.ttf",
    )
    fams = await _families(diatype)
    assert list(fams) == ["Diatype Rounded Mono"]
    assert fams["Diatype Rounded Mono"]["id"] == result["survivingFamilyId"]


@pytest.mark.asyncio
async def test_rename_keeps_the_old_name_attached(api_client: AsyncClient) -> None:
    await _upload(api_client, build_ttf(family="Acme"), "acme.ttf")
    acme = (await _families(api_client))["Acme"]
    resp = await api_client.patch(
        f"/api/font-families/{acme['id']}",
        headers=AUTH_HEADERS,
        json={"name": "Acme Grotesk"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["isAutoGrouped"] is False

    await _upload(
        api_client,
        build_ttf(family="Acme", subfamily="Bold", weight_class=700),
        "b.ttf",
    )
    await api_client.post("/api/font-families/regroup", headers=AUTH_HEADERS)
    fams = await _families(api_client)
    assert list(fams) == ["Acme Grotesk"]
    assert fams["Acme Grotesk"]["styleCount"] == 2


# ---------- Styles ----------


@pytest.mark.asyncio
async def test_extract_moves_a_style_into_its_own_family(
    diatype: AsyncClient,
) -> None:
    fams = await _families(diatype)
    detail = await _detail(diatype, fams[DIATYPE]["id"])
    bold = next(m for m in detail["members"] if m["subfamilyName"] == "Bold")

    resp = await diatype.post(
        f"/api/font-families/{fams[DIATYPE]['id']}/fonts/{bold['fontId']}/extract",
        headers=AUTH_HEADERS,
        json={"name": "Diatype Bold"},
    )
    assert resp.status_code == 201, resp.text
    assert [m["fontId"] for m in resp.json()["members"]] == [bold["fontId"]]

    await diatype.post("/api/font-families/regroup", headers=AUTH_HEADERS)
    fams = await _families(diatype)
    assert fams["Diatype Bold"]["styleCount"] == 1
    assert fams[DIATYPE]["styleCount"] == 1


@pytest.mark.asyncio
async def test_move_style_and_empty_source_disappears(diatype: AsyncClient) -> None:
    fams = await _families(diatype)
    vf = await _detail(diatype, fams[DIATYPE_VF]["id"])
    resp = await diatype.post(
        f"/api/font-families/{fams[DIATYPE]['id']}/fonts",
        headers=AUTH_HEADERS,
        json={"fontIds": [vf["members"][0]["fontId"]]},
    )
    assert resp.status_code == 200, resp.text
    assert len(resp.json()["members"]) == 3

    resp = await diatype.get("/api/font-families", headers=AUTH_HEADERS)
    assert [f["name"] for f in resp.json()["items"]] == [DIATYPE]


@pytest.mark.asyncio
async def test_style_name_override_keeps_the_file_name(diatype: AsyncClient) -> None:
    fams = await _families(diatype)
    vf = await _detail(diatype, fams[DIATYPE_VF]["id"])
    font_id = vf["members"][0]["fontId"]
    url = f"/api/font-families/{fams[DIATYPE_VF]['id']}/fonts/{font_id}/style-name"

    resp = await diatype.put(url, headers=AUTH_HEADERS, json={"styleName": "Variable"})
    assert resp.status_code == 200, resp.text
    member = resp.json()["members"][0]
    assert member["styleNameOverride"] == "Variable"
    assert member["subfamilyName"] == "Regular"

    font = (await diatype.get(f"/api/fonts/{font_id}", headers=AUTH_HEADERS)).json()
    assert font["styleNameOverride"] == "Variable"
    assert font["subfamilyName"] == "Regular"

    resp = await diatype.put(url, headers=AUTH_HEADERS, json={"styleName": "  "})
    assert resp.json()["members"][0]["styleNameOverride"] is None


# ---------- Retour à l'automatique ----------


@pytest.mark.asyncio
async def test_reset_undoes_a_merge(diatype: AsyncClient) -> None:
    fams = await _families(diatype)
    result = await _merge(diatype, [fams[DIATYPE]["id"], fams[DIATYPE_VF]["id"]])
    resp = await diatype.post(
        f"/api/font-families/{result['survivingFamilyId']}/reset",
        headers=AUTH_HEADERS,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["fontsRegrouped"] == 3

    fams = await _families(diatype)
    assert set(fams) == {DIATYPE, DIATYPE_VF}
    assert fams[DIATYPE]["isAutoGrouped"] is True
    assert fams[DIATYPE]["styleCount"] == 2

    # Plus d'alias : une nouvelle variable reste dans sa propre famille.
    await _upload(
        diatype,
        build_ttf(family=DIATYPE_VF, subfamily="Italic", italic=True),
        "vfi.ttf",
    )
    assert (await _families(diatype))[DIATYPE_VF]["styleCount"] == 2


@pytest.mark.asyncio
async def test_delete_family_never_hides_fonts(diatype: AsyncClient) -> None:
    fams = await _families(diatype)
    resp = await diatype.delete(
        f"/api/font-families/{fams[DIATYPE]['id']}", headers=AUTH_HEADERS
    )
    assert resp.status_code == 204, resp.text
    fams = await _families(diatype)
    assert fams[DIATYPE]["styleCount"] == 2


# ---------- Droits ----------


@pytest.mark.asyncio
async def test_members_cannot_curate_the_shared_library(
    diatype: AsyncClient,
) -> None:
    async for db in app.dependency_overrides[get_db]():
        await seed_session(db, MEMBER_TOKEN, email="member@example.com", role="member")
    fams = await _families(diatype)
    ids = [fams[DIATYPE]["id"], fams[DIATYPE_VF]["id"]]

    calls = [
        diatype.get("/api/font-families/suggestions", headers=MEMBER_HEADERS),
        diatype.post(
            "/api/font-families/merge",
            headers=MEMBER_HEADERS,
            json={"familyIds": ids},
        ),
        diatype.patch(
            f"/api/font-families/{ids[0]}", headers=MEMBER_HEADERS, json={"name": "X"}
        ),
        diatype.post(f"/api/font-families/{ids[0]}/reset", headers=MEMBER_HEADERS),
        diatype.post("/api/font-families/regroup", headers=MEMBER_HEADERS),
    ]
    for call in calls:
        resp = await call
        assert resp.status_code == 403, resp.text
    # La lecture reste ouverte à tous les comptes.
    resp = await diatype.get("/api/font-families", headers=MEMBER_HEADERS)
    assert resp.status_code == 200
