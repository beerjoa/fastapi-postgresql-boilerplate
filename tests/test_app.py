import pytest

from app import __version__


def test_version():
    assert __version__ == "0.3.0"


@pytest.mark.asyncio
async def test_static_api_documentation(client):
    for path, assets in (
        ("/docs", ("/static/swagger-ui-bundle.js", "/static/swagger-ui.css")),
        ("/redoc", ("/static/redoc.standalone.js",)),
    ):
        page = await client.get(path)
        assert page.status_code == 200
        assert "/openapi.json" in page.text
        for asset in assets:
            assert asset.rsplit("/", 1)[-1] in page.text
            response = await client.get(asset)
            assert response.status_code == 200 and response.content

    redirect = await client.get("/docs/oauth2-redirect")
    assert redirect.status_code == 200
    assert "swaggerUIRedirectOauth2" in redirect.text
