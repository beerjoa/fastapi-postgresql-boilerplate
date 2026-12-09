"""BASE-02: runtime route table and OpenAPI summary of the seven v1 routes (observed contract)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio

ROUTES = {
    ("DELETE", "/api/v1/users", "user:delete-by-id"),
    ("GET", "/api/v1/auth/info", "auth:info"),
    ("GET", "/api/v1/users", "users:all"),
    ("GET", "/api/v1/users/{user_id}", "user:info-by-id"),
    ("PATCH", "/api/v1/users", "user:patch-by-id"),
    ("POST", "/api/v1/auth/signin", "auth:signin"),
    ("POST", "/api/v1/auth/signup", "auth:signup"),
}

# (method, path) -> (operationId, tag, [(in, name, required)], body schema, success status, secured)
OPENAPI = {
    ("DELETE", "/api/v1/users"): ("user_delete_by_id_api_v1_users_delete", "users", [], None, "200", True),
    ("GET", "/api/v1/auth/info"): ("auth_info_api_v1_auth_info_get", "auth", [], None, "200", True),
    ("GET", "/api/v1/users"): (
        "users_all_api_v1_users_get",
        "users",
        [("query", "limit", False), ("query", "skip", False)],
        None,
        "200",
        False,
    ),
    ("GET", "/api/v1/users/{user_id}"): (
        "user_info_by_id_api_v1_users__user_id__get",
        "users",
        [("path", "user_id", True)],
        None,
        "200",
        True,
    ),
    ("PATCH", "/api/v1/users"): ("user_patch_by_id_api_v1_users_patch", "users", [], "UserInUpdate", "200", True),
    ("POST", "/api/v1/auth/signin"): ("auth_signin_api_v1_auth_signin_post", "auth", [], "UserInSignIn", "200", False),
    ("POST", "/api/v1/auth/signup"): ("auth_signup_api_v1_auth_signup_post", "auth", [], "UserInCreate", "201", False),
}


async def test_runtime_route_table_has_exactly_the_seven_documented_routes(initialized_app) -> None:
    found = [(method, route.path, route.name) for route in initialized_app.routes if route.path.startswith("/api") for method in (route.methods or ())]
    assert len(found) == len(ROUTES)
    assert set(found) == ROUTES


async def test_openapi_describes_the_seven_routes(client) -> None:
    spec = (await client.get("/openapi.json")).json()
    assert {(m.upper(), p) for p, ops in spec["paths"].items() for m in ops} == set(OPENAPI)
    assert spec["components"]["securitySchemes"] == {"RWAPIKeyHeader": {"type": "apiKey", "in": "header", "name": "Authorization"}}
    for (method, path), (op_id, tag, params, body, ok, secured) in OPENAPI.items():
        op = spec["paths"][path][method.lower()]
        assert op["operationId"] == op_id, (method, path)
        assert op["tags"] == [tag]
        assert sorted((p["in"], p["name"], p["required"]) for p in op.get("parameters", [])) == params
        ref = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {}).get("$ref")
        assert ref == (f"#/components/schemas/{body}" if body else None)
        assert op["responses"][ok]["content"]["application/json"]["schema"] == {"$ref": "#/components/schemas/UserResponse"}
        assert op.get("security") == ([{"RWAPIKeyHeader": []}] if secured else None)

    listing = spec["paths"]["/api/v1/users"]["get"]
    assert set(listing["responses"]) == {"200", "400", "422", "500"}
    assert {p["name"]: (p["schema"]["default"], p["schema"]["anyOf"]) for p in listing["parameters"]} == {
        "skip": (0, [{"type": "integer"}, {"type": "null"}]),
        "limit": (100, [{"type": "integer"}, {"type": "null"}]),
    }
