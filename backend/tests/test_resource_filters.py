from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.db import get_db
from app.main import app
from app.models import Resource
from app.modules.auth.dependencies import get_current_user


START = (datetime.now(UTC) + timedelta(days=1)).replace(
    hour=14, minute=0, second=0, microsecond=0
)
END = START + timedelta(minutes=90)


def _resource(
    resource_id: int,
    *,
    name: str,
    category: str,
    kind: str,
    capacity: int | None,
    features: list[str],
    location: str,
    status: str = "ACTIVE",
    equipment_type: str | None = None,
) -> Resource:
    return Resource(
        id=resource_id,
        name=name,
        category=category,
        kind=kind,
        capacity=capacity,
        features=features,
        location=location,
        status=status,
        equipment_type=equipment_type,
    )


RESOURCES = (
    _resource(
        1,
        name="Group Study Room 202",
        category="study_room",
        kind="ROOM",
        capacity=6,
        features=["whiteboard", "projector", "wheelchair_accessible", "quiet"],
        location="Demo Campus Library, Floor 2",
    ),
    _resource(
        2,
        name="Group Study Room 203",
        category="study_room",
        kind="ROOM",
        capacity=4,
        features=["whiteboard", "quiet"],
        location="Demo Campus Library, Floor 2",
    ),
    _resource(
        3,
        name="Large Meeting Room 110",
        category="meeting_room",
        kind="ROOM",
        capacity=12,
        features=["projector", "video_conferencing", "hdmi", "wheelchair_accessible"],
        location="Student Center, Floor 1",
    ),
    _resource(
        4,
        name="Music Practice Room 3",
        category="music_room",
        kind="ROOM",
        capacity=2,
        features=["piano", "soundproof", "quiet"],
        location="Fine Arts Building, Floor 1",
    ),
    _resource(
        5,
        name="Laptop Cart Laptop 01",
        category="laptop",
        kind="EQUIPMENT",
        capacity=None,
        features=["hdmi", "usb_c", "webcam"],
        location="Library Equipment Desk",
        equipment_type="laptop",
    ),
    _resource(
        6,
        name="Canon Camera Kit 01",
        category="camera",
        kind="EQUIPMENT",
        capacity=None,
        features=["tripod", "sd_card", "carrying_case"],
        location="Media Lab Equipment Desk",
        equipment_type="camera",
    ),
    _resource(
        7,
        name="VR Headset Kit 01",
        category="vr_equipment",
        kind="EQUIPMENT",
        capacity=None,
        features=["controllers", "carrying_case", "usb_c"],
        location="Innovation Lab",
        equipment_type="vr_headset",
    ),
    _resource(
        8,
        name="Study Room Under Maintenance",
        category="study_room",
        kind="ROOM",
        capacity=8,
        features=["whiteboard", "projector"],
        location="Demo Campus Library, Floor 3",
        status="MAINTENANCE",
    ),
)


class ScalarRows:
    def __init__(self, rows: tuple[Any, ...]) -> None:
        self.rows = rows

    def all(self) -> list[Any]:
        return list(self.rows)

    def __iter__(self):
        return iter(self.rows)


class ExecuteResult:
    def __init__(self, rows: tuple[int, ...]) -> None:
        self.rows = rows

    def scalars(self) -> ScalarRows:
        return ScalarRows(self.rows)


class FakeSession:
    def __init__(self) -> None:
        self.blocked_resource_ids: tuple[int, ...] = ()
        self.last_allocation_query = ""
        self.last_allocation_params: dict[str, datetime] = {}

    def scalars(self, _statement: object) -> ScalarRows:
        return ScalarRows(RESOURCES)

    def execute(
        self, statement: object, params: dict[str, datetime]
    ) -> ExecuteResult:
        self.last_allocation_query = str(statement)
        self.last_allocation_params = params
        return ExecuteResult(self.blocked_resource_ids)


@pytest.fixture
def fake_db() -> FakeSession:
    return FakeSession()


@pytest.fixture(autouse=True)
def override_dependencies(fake_db: FakeSession):
    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_current_user] = lambda: object()
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


def _time_params(**overrides: object) -> dict[str, object]:
    return {
        "startTime": START.isoformat(),
        "endTime": END.isoformat(),
        **overrides,
    }


def test_filters_by_category(client: TestClient) -> None:
    response = client.get("/api/v1/resources/availability", params={"category": "laptop"})

    assert response.status_code == 200
    body = response.json()
    assert [item["category"] for item in body["items"]] == ["laptop"]
    assert body["items"][0]["capacity"] is None
    assert body["items"][0]["isAvailable"] is None
    assert body["filters"]["category"] == "laptop"


def test_min_capacity_excludes_equipment_without_capacity(client: TestClient) -> None:
    response = client.get("/api/v1/resources/availability", params={"minCapacity": 4})

    assert response.status_code == 200
    body = response.json()
    assert body["items"]
    assert all(item["capacity"] is not None and item["capacity"] >= 4 for item in body["items"])
    assert all(item["category"] not in {"laptop", "camera", "vr_equipment"} for item in body["items"])


def test_features_filter_requires_all_selected_features_and_deduplicates_request(
    client: TestClient,
) -> None:
    response = client.get(
        "/api/v1/resources/availability",
        params={"features": "whiteboard,projector,whiteboard"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["filters"]["features"] == ["whiteboard", "projector"]
    assert body["items"]
    assert all({"whiteboard", "projector"}.issubset(item["features"]) for item in body["items"])


def test_combined_filters_use_and_behavior(client: TestClient) -> None:
    response = client.get(
        "/api/v1/resources/availability",
        params={
            "category": "study_room",
            "minCapacity": 5,
            "features": "whiteboard,projector",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body["items"]] == ["1"]
    assert body["items"][0]["category"] == "study_room"
    assert body["items"][0]["capacity"] >= 5


def test_equipment_category_and_capacity_combination_is_empty(client: TestClient) -> None:
    response = client.get(
        "/api/v1/resources/availability",
        params={"category": "camera", "minCapacity": 1},
    )

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["pagination"] == {
        "page": 1, "pageSize": 20, "totalItems": 0, "totalPages": 0,
    }


def test_pagination_follows_filtering_and_stable_sort(client: TestClient) -> None:
    response = client.get(
        "/api/v1/resources/availability",
        params={"category": "study_room", "page": 2, "pageSize": 1},
    )

    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body["items"]] == ["1"]
    assert body["pagination"] == {
        "page": 2, "pageSize": 1, "totalItems": 2, "totalPages": 2,
    }


def test_page_past_last_returns_empty_items_with_total(client: TestClient) -> None:
    response = client.get(
        "/api/v1/resources/availability",
        params={"category": "camera", "page": 3, "pageSize": 1},
    )

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["pagination"] == {
        "page": 3, "pageSize": 1, "totalItems": 1, "totalPages": 1,
    }


def test_combined_filters_and_availability_use_and_behavior(
    client: TestClient, fake_db: FakeSession
) -> None:
    fake_db.blocked_resource_ids = (1,)
    response = client.get(
        "/api/v1/resources/availability",
        params=_time_params(
            category="study_room", minCapacity=5, features="whiteboard,projector"
        ),
    )

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["pagination"]["totalItems"] == 0


def test_default_available_only_excludes_overlapping_resource(
    client: TestClient, fake_db: FakeSession
) -> None:
    fake_db.blocked_resource_ids = (1,)

    response = client.get(
        "/api/v1/resources/availability",
        params=_time_params(category="study_room"),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["filters"]["availableOnly"] is True
    assert [item["id"] for item in body["items"]] == ["2"]
    assert body["items"][0]["isAvailable"] is True


def test_available_only_false_returns_free_then_blocked_resources(
    client: TestClient, fake_db: FakeSession
) -> None:
    fake_db.blocked_resource_ids = (1,)

    response = client.get(
        "/api/v1/resources/availability",
        params=_time_params(category="study_room", availableOnly="false"),
    )

    assert response.status_code == 200
    items = response.json()["items"]
    assert [(item["id"], item["isAvailable"]) for item in items] == [
        ("2", True),
        ("1", False),
    ]


def test_allocation_query_uses_unreleased_half_open_overlap(
    client: TestClient, fake_db: FakeSession
) -> None:
    response = client.get("/api/v1/resources/availability", params=_time_params())

    assert response.status_code == 200
    normalized_sql = " ".join(fake_db.last_allocation_query.split())
    assert "released_at IS NULL" in normalized_sql
    assert "start_time < :requested_end" in normalized_sql
    assert "end_time > :requested_start" in normalized_sql
    assert fake_db.last_allocation_params == {
        "requested_start": START,
        "requested_end": END,
    }


def test_maintenance_resource_is_never_returned(client: TestClient) -> None:
    response = client.get(
        "/api/v1/resources/availability",
        params=_time_params(category="study_room", availableOnly="false"),
    )

    assert response.status_code == 200
    assert "8" not in {item["id"] for item in response.json()["items"]}


def test_available_only_is_ignored_without_time_range(client: TestClient) -> None:
    response = client.get(
        "/api/v1/resources/availability",
        params={"category": "study_room", "availableOnly": "true"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["filters"]["availableOnly"] is None
    assert all(item["isAvailable"] is None for item in body["items"])


def test_unknown_category_returns_422(client: TestClient) -> None:
    response = client.get(
        "/api/v1/resources/availability", params={"category": "studio_room"}
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "Unknown resource category: studio_room"}


def test_unknown_feature_returns_422(client: TestClient) -> None:
    response = client.get(
        "/api/v1/resources/availability",
        params={"features": "whiteboard,espresso"},
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "Unknown resource feature: espresso"}


@pytest.mark.parametrize(
    "params",
    [
        {"category": ""},
        {"category": "STUDY_ROOM"},
        {"features": ""},
        {"features": "whiteboard,"},
        {"minCapacity": 0},
        {"minCapacity": "two"},
        {"page": 0},
        {"pageSize": 101},
    ],
)
def test_invalid_filter_and_page_values_return_422(
    client: TestClient, params: dict[str, object]
) -> None:
    response = client.get("/api/v1/resources/availability", params=params)

    assert response.status_code == 422


def test_partial_time_range_returns_422(client: TestClient) -> None:
    response = client.get(
        "/api/v1/resources/availability",
        params={"startTime": START.isoformat()},
    )

    assert response.status_code == 422
    assert response.json() == {
        "detail": "startTime and endTime must both be provided for availability filtering"
    }


@pytest.mark.parametrize(
    ("start_time", "end_time", "detail"),
    [
        (
            START.replace(tzinfo=None),
            END.replace(tzinfo=None),
            "startTime and endTime must include a timezone",
        ),
        (END, START, "startTime must be before endTime"),
        (
            START - timedelta(days=2),
            END - timedelta(days=2),
            "startTime must not be in the past",
        ),
        (
            START,
            START + timedelta(minutes=5),
            "reservation duration must be at least 15 minutes",
        ),
    ],
)
def test_invalid_time_ranges_return_422(
    client: TestClient,
    start_time: datetime,
    end_time: datetime,
    detail: str,
) -> None:
    response = client.get(
        "/api/v1/resources/availability",
        params={
            "startTime": start_time.isoformat(),
            "endTime": end_time.isoformat(),
        },
    )

    assert response.status_code == 422
    assert response.json() == {"detail": detail}


def test_unaligned_time_range_returns_422(client: TestClient) -> None:
    response = client.get(
        "/api/v1/resources/availability",
        params={
            "startTime": (START + timedelta(minutes=10)).isoformat(),
            "endTime": (END + timedelta(minutes=10)).isoformat(),
        },
    )

    assert response.status_code == 422
    assert response.json() == {
        "detail": "startTime and endTime must align to 15-minute increments"
    }


def test_duration_over_booking_limit_returns_422(client: TestClient) -> None:
    response = client.get(
        "/api/v1/resources/availability",
        params={
            "startTime": START.isoformat(),
            "endTime": (START + timedelta(minutes=135)).isoformat(),
        },
    )

    assert response.status_code == 422
    assert response.json() == {
        "detail": "reservation duration must not exceed 120 minutes"
    }


def test_start_beyond_booking_window_returns_422(client: TestClient) -> None:
    far_start = START + timedelta(days=8)
    response = client.get(
        "/api/v1/resources/availability",
        params={
            "startTime": far_start.isoformat(),
            "endTime": (far_start + timedelta(hours=1)).isoformat(),
        },
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "startTime must be within 7 days"}


def test_endpoint_requires_authentication(client: TestClient) -> None:
    app.dependency_overrides.pop(get_current_user)

    response = client.get("/api/v1/resources/availability")

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "AUTHENTICATION_REQUIRED"
