import logging
from datetime import datetime
from typing import List, Optional
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status, HTTPException, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlmodel import Session, select
from sqlalchemy.exc import IntegrityError

from database import create_db_and_tables, get_session
from models import Product, Supplier
from schemas import ProductCreate, SupplierCreate, StockAdjustment, ALLOWED_CATEGORIES

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("techvault")

@asynccontextmanager
async def lifespan(app: FastAPI):
    create_db_and_tables()
    yield

app = FastAPI(title="TechVault Inventory API", lifespan=lifespan)

# Helper for uniform errors
def create_error_response(status_code: int, message: str, path: str, errors: Optional[List[dict]] = None):
    return JSONResponse(
        status_code=status_code,
        content={
            "success": False,
            "status_code": status_code,
            "message": message,
            "errors": errors or [],
            "timestamp": datetime.utcnow().isoformat(),
            "path": path
        }
    )

# --- Exception Handlers ---
@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    logger.warning(f"HTTP Exception on {request.url.path}: {exc.detail}")
    return create_error_response(
        status_code=exc.status_code,
        message=str(exc.detail),
        path=request.url.path
    )

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    formatted_errors = []
    for error in exc.errors():
        field_path = " -> ".join([str(loc) for loc in error["loc"]])
        formatted_errors.append({
            "field": field_path,
            "error": error["msg"]
        })
    
    return create_error_response(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        message="Request validation failed. Please check your inputs.",
        path=request.url.path,
        errors=formatted_errors
    )

@app.exception_handler(IntegrityError)
async def integrity_error_handler(request: Request, exc: IntegrityError):
    logger.error(f"Database Integrity Error: {str(exc)}")
    message = "A database integrity constraint was violated."
    if "sku" in str(exc).lower():
        message = "A product with this SKU already exists in the inventory."
    elif "email" in str(exc).lower():
        message = "A supplier with this email already exists."

    return create_error_response(
        status_code=status.HTTP_409_CONFLICT,
        message=message,
        path=request.url.path
    )

@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    logger.critical(f"Unhandled Server Error: {str(exc)}", exc_info=True)
    return create_error_response(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        message="An unexpected internal server error occurred.",
        path=request.url.path
    )

# --- Routes ---
@app.post("/suppliers/", status_code=status.HTTP_201_CREATED)
def create_supplier(data: SupplierCreate, session: Session = Depends(get_session)):
    supplier = Supplier(**data.model_dump())
    session.add(supplier)
    session.commit()
    session.refresh(supplier)
    return supplier

@app.post("/products/", status_code=status.HTTP_201_CREATED)
def create_product(data: ProductCreate, session: Session = Depends(get_session)):
    if data.supplier_id:
        supplier = session.get(Supplier, data.supplier_id)
        if not supplier:
            raise HTTPException(status_code=400, detail=f"Supplier with ID {data.supplier_id} does not exist.")
            
    product = Product(**data.model_dump())
    session.add(product)
    session.commit()
    session.refresh(product)
    return product

@app.patch("/products/bulk-update")
def bulk_update_price(category: str, discount_percent: float, session: Session = Depends(get_session)):
    if discount_percent < 0 or discount_percent > 100:
        raise HTTPException(status_code=400, detail="Discount percentage must be between 0 and 100.")

    cat_match = next((c for c in ALLOWED_CATEGORIES if c.lower() == category.lower()), None)
    if not cat_match:
        raise HTTPException(status_code=400, detail=f"Invalid category '{category}'.")

    statement = select(Product).where(Product.category == cat_match)
    products = session.exec(statement).all()

    if not products:
        raise HTTPException(status_code=404, detail=f"No products found in category '{cat_match}'.")

    updated_count = 0
    skipped_products = []

    for product in products:
        discount_amount = product.price * (discount_percent / 100.0)
        new_price = round(product.price - discount_amount, 2)

        if new_price < 100.0:
            skipped_products.append({
                "product_id": product.id,
                "name": product.name,
                "current_price": product.price,
                "calculated_price": new_price,
                "reason": "New price drops below minimum 100 KSh threshold."
            })
            continue

        product.price = new_price
        product.updated_at = datetime.utcnow()
        session.add(product)
        updated_count += 1

    session.commit()

    return {
        "success": True,
        "message": f"Bulk update processed for category '{cat_match}'.",
        "updated_count": updated_count,
        "skipped_count": len(skipped_products),
        "skipped_details": skipped_products
    }

@app.patch("/products/adjust-stock")
def adjust_stock(adjustments: List[StockAdjustment], session: Session = Depends(get_session)):
    successful_updates = []
    failed_updates = []

    for adj in adjustments:
        product = session.get(Product, adj.product_id)
        
        if not product:
            failed_updates.append({
                "product_id": adj.product_id,
                "reason": f"Product with ID {adj.product_id} does not exist."
            })
            continue

        new_stock = product.stock + adj.quantity_to_add
        if new_stock > 5000:
            failed_updates.append({
                "product_id": adj.product_id,
                "name": product.name,
                "current_stock": product.stock,
                "requested_add": adj.quantity_to_add,
                "reason": f"New stock ({new_stock}) exceeds maximum capacity of 5,000 units."
            })
            continue

        product.stock = new_stock
        product.updated_at = datetime.utcnow()
        session.add(product)
        successful_updates.append({
            "product_id": product.id,
            "name": product.name,
            "previous_stock": product.stock - adj.quantity_to_add,
            "new_stock": product.stock
        })

    session.commit()

    return {
        "success": True,
        "total_processed": len(adjustments),
        "successful_count": len(successful_updates),
        "failed_count": len(failed_updates),
        "successful_updates": successful_updates,
        "failed_updates": failed_updates
    }