import pytest
from fastapi.testclient import TestClient
from sqlmodel import SQLModel, create_engine, Session
from sqlmodel.pool import StaticPool

from main import app
from database import get_session

# Set up an in-memory database for isolated test execution
@pytest.fixture(name="session")
def session_fixture():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session

@pytest.fixture(name="client")
def client_fixture(session: Session):
    def get_session_override():
        return session
    
    app.dependency_overrides[get_session] = get_session_override
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()

# --- Tests ---
def test_create_valid_product(client: TestClient):
    payload = {
        "name": "Dell XPS 15 Laptop",
        "description": "Premium laptop with Intel i7 processor, 16GB RAM, 512GB SSD.",
        "brand": "Dell",
        "category": "Laptops",
        "price": 185000,
        "stock": 15,
        "warranty_months": 24,
        "sku": "LAP-DEL-0001"
    }
    response = client.post("/products/", json=payload)
    assert response.status_code == 201
    assert response.json()["name"] == "Dell XPS 15 Laptop"

def test_invalid_product_validations(client: TestClient):
    payload = {
        "name": "dell xps 15",  # Fails: capital start
        "description": "Good laptop",
        "brand": "InvalidBrand", # Fails: allowed brands
        "category": "Laptops",
        "price": 185000.123,     # Fails: decimal places
        "stock": -5,             # Fails: negative stock
        "warranty_months": 48,   # Fails: max months
        "sku": "LAP-DEL-0001"
    }
    response = client.post("/products/", json=payload)
    assert response.status_code == 422
    data = response.json()
    assert data["success"] is False
    assert len(data["errors"]) >= 4

def test_price_warranty_cross_validation(client: TestClient):
    payload = {
        "name": "High End Gaming PC",
        "description": "Powerful desktop setup for gaming.",
        "brand": "Corsair",
        "category": "Processors",
        "price": 80000,          # Price > 50,000
        "stock": 5,
        "warranty_months": 6,    # Fails: needs at least 12 months
        "sku": "PRO-COR-0001"
    }
    response = client.post("/products/", json=payload)
    assert response.status_code == 422
    assert "Products priced above 50,000 KSh must have at least 12 months warranty" in str(response.json())

def test_bulk_update_price_with_threshold(client: TestClient):
    # Setup product
    prod = {
        "name": "Budget Mouse",
        "description": "Simple optical wired mouse.",
        "brand": "Logitech",
        "category": "Mice",
        "price": 110.00,
        "stock": 100,
        "warranty_months": 6,
        "sku": "MOU-LOG-0001"
    }
    client.post("/products/", json=prod)
    
    # 20% discount on KSh 110 brings it to KSh 88 (below 100 threshold)
    res = client.patch("/products/bulk-update?category=Mice&discount_percent=20")
    assert res.status_code == 200
    assert res.json()["skipped_count"] == 1
    assert res.json()["updated_count"] == 0