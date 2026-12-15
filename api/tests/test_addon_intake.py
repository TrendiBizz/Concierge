import pytest
from fastapi import HTTPException
from app.addon_intake import catalog, build, Selection


@pytest.mark.parametrize("kind,total", [("concierge", 22), ("seo", 15)])
def test_catalog(kind, total):
    c = catalog(kind)
    ids = {a["id"] for a in c["addons"]}
    assert len(ids) == total
    for b in c["business_types"].values():
        assert set(b["recommended_addons"] + b["optional_relevant_addons"]) <= ids
    for a in c["addons"]:
        assert "setup_steps" not in a
        key = a["id"]
        s = Selection(catalog_id=c["catalog_id"], business_type="other_custom", selected_addons=[key,key])
        args = (s, kind, "Sample", "test@example.com")
        if any(f["required"] for f in a["intake_fields"]):
            with pytest.raises(HTTPException):
                build(*args)
        s.intake_data[key] = {f["key"]: {"checkbox": True, "email": "test@example.com",
            "number": 5, "url": "https://example.com", "select": f.get("options", [""])[0]
        }.get(f["type"], "Example") for f in a["intake_fields"]}
        result = build(*args)
        assert result["selected_count"] == 1
        assert not result["provisioning_queue"][0]["smoke_test_passed"]
        with pytest.raises(HTTPException):
            build(s, "security", "Sample", "test@example.com")
        s.intake_data[key]["unexpected"] = True
        with pytest.raises(HTTPException):
            build(*args)
