import re
from typing import Optional
from pydantic import BaseModel, EmailStr, field_validator, ValidationInfo, Field

ALLOWED_BRANDS = ["HP", "Dell", "Lenovo", "Apple", "Samsung", "Intel", "AMD", "Corsair", "Logitech", "Other"]
ALLOWED_CATEGORIES = ["Laptops", "Monitors", "Storage", "Processors", "Memory", "Keyboards", "Mice", "Accessories"]
CATEGORY_ABBRS = {
    "Laptops": "LAP", "Monitors": "MON", "Storage": "STO",
    "Processors": "PRO", "Memory": "MEM", "Keyboards": "KEY",
    "Mice": "MOU", "Accessories": "ACC"
}

class ProductCreate(BaseModel):
    name: str
    description: str
    brand: str
    category: str
    price: float
    stock: int
    warranty_months: int
    sku: str
    supplier_id: Optional[int] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        v = v.strip()
        if not v[0].isupper():
            raise ValueError("Product name must start with a capital letter.")
        if not re.match(r"^[A-Za-z0-9\s\-]+$", v):
            raise ValueError("Product name can only contain letters, numbers, spaces, and hyphens.")
        return v

    @field_validator("brand")
    @classmethod
    def validate_brand(cls, v: str) -> str:
        v_clean = v.strip()
        brand_map = {b.lower(): b for b in ALLOWED_BRANDS}
        if v_clean.lower() not in brand_map:
            raise ValueError(f"Brand must be one of: {', '.join(ALLOWED_BRANDS)}")
        return brand_map[v_clean.lower()]

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str) -> str:
        v_clean = v.strip()
        cat_map = {c.lower(): c for c in ALLOWED_CATEGORIES}
        if v_clean.lower() not in cat_map:
            raise ValueError(f"Category must be one of: {', '.join(ALLOWED_CATEGORIES)}")
        return cat_map[v_clean.lower()]

    @field_validator("price")
    @classmethod
    def validate_price(cls, v: float) -> float:
        if v < 100:
            raise ValueError("Minimum product price is 100 KSh.")
        if v > 500000:
            raise ValueError("Maximum allowed product price is 500,000 KSh.")
        if round(v, 2) != v:
            raise ValueError("Price must have at most 2 decimal places.")
        return round(v, 2)

    @field_validator("sku")
    @classmethod
    def validate_sku(cls, v: str) -> str:
        pattern = r"^[A-Z]{3,4}-[A-Z]{2,4}-[0-9]{4}$"
        if not re.match(pattern, v):
            raise ValueError("SKU format must be CAT-BRAND-XXXX (e.g., LAP-HP-0001).")
        
        cat_part = v.split("-")[0]
        if cat_part not in CATEGORY_ABBRS.values():
            raise ValueError(f"SKU category prefix '{cat_part}' is invalid. Allowed: {list(CATEGORY_ABBRS.values())}")
        return v

    @field_validator("warranty_months")
    @classmethod
    def validate_warranty(cls, v: int, info: ValidationInfo) -> int:
        if v < 0 or v > 36:
            raise ValueError("Warranty must be between 0 and 36 months.")
        
        price = info.data.get("price")
        if price and price > 50000 and v < 12:
            raise ValueError("Products priced above 50,000 KSh must have at least 12 months warranty.")
        return v


class SupplierCreate(BaseModel):
    name: str
    contact_person: str
    email: EmailStr
    phone: str
    is_active: bool = True

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        pattern = r"^(?:\+254|0)[17]\d{8}$"
        clean_phone = v.replace(" ", "").replace("-", "")
        if not re.match(pattern, clean_phone):
            raise ValueError("Invalid Kenyan phone number format. Examples: +254712345678 or 0712345678.")
        return clean_phone


class StockAdjustment(BaseModel):
    product_id: int
    quantity_to_add: int = Field(gt=0, description="Quantity to add must be greater than 0")