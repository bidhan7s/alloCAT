from fastapi.testclient import TestClient

from app.main import app


def test_filters_by_category() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/resources/availability?category=laptop")

    assert response.status_code == 200
    body = response.json()
    assert [item["category"] for item in body["items"]] == ["laptop"]
    assert body["items"][0]["capacity"] is None
    assert body["items"][0]["isAvailable"] is None
    assert body["filters"]["category"] == "laptop"


def test_min_capacity_excludes_equipment_without_capacity() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/resources/availability?minCapacity=4")

    assert response.status_code == 200
    body = response.json()
    assert body["items"]
    assert all(item["capacity"] is not None and item["capacity"] >= 4 for item in body["items"])
    assert all(item["category"] not in {"laptop", "camera", "vr_equipment"} for item in body["items"])


def test_features_filter_requires_all_selected_features_and_deduplicates_request() -> None:
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/resources/availability?features=whiteboard,projector,whiteboard"
        )

    assert response.status_code == 200
    body = response.json()
    assert body["filters"]["features"] == ["whiteboard", "projector"]
    assert body["items"]
    assert all({"whiteboard", "projector"}.issubset(item["features"]) for item in body["items"])


def test_combined_filters_use_and_behavior() -> None:
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/resources/availability"
            "?category=study_room&minCapacity=5&features=whiteboard,projector"
        )

    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body["items"]] == ["res_001"]
    assert body["items"][0]["category"] == "study_room"
    assert body["items"][0]["capacity"] >= 5


def test_valid_time_range_marks_matching_resources_available() -> None:
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/resources/availability"
            "?category=study_room"
            "&startTime=2099-10-05T14:00:00-05:00"
            "&endTime=2099-10-05T15:30:00-05:00"
        )

    assert response.status_code == 200
    body = response.json()
    assert body["filters"]["availableOnly"] is True
    assert body["items"]
    assert all(item["isAvailable"] is True for item in body["items"])


def test_available_only_is_ignored_without_time_range() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/resources/availability?category=study_room&availableOnly=true")

    assert response.status_code == 200
    body = response.json()
    assert body["filters"]["availableOnly"] is None
    assert all(item["isAvailable"] is None for item in body["items"])


def test_unknown_category_returns_422() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/resources/availability?category=studio_room")

    assert response.status_code == 422
    assert response.json() == {"detail": "Unknown resource category: studio_room"}


def test_unknown_feature_returns_422() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/resources/availability?features=whiteboard,espresso")

    assert response.status_code == 422
    assert response.json() == {"detail": "Unknown resource feature: espresso"}


def test_partial_time_range_returns_422() -> None:
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/resources/availability?startTime=2099-10-05T14:00:00-05:00"
        )

    assert response.status_code == 422
    assert response.json() == {
        "detail": "startTime and endTime must both be provided for availability filtering"
    }


def test_unaligned_time_range_returns_422() -> None:
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/resources/availability"
            "?startTime=2099-10-05T14:10:00-05:00"
            "&endTime=2099-10-05T15:10:00-05:00"
        )

    assert response.status_code == 422
    assert response.json() == {
        "detail": "startTime and endTime must align to 15-minute increments"
    }
