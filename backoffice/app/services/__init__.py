"""Service layer: business rules live here, not in views or models."""

from flask import current_app

from ..extensions import db
from .catalog import Catalog, load_catalog
from .products_client import ProductsClient
from .stock_service import StockService
from .user_service import UserService


def get_products_client() -> ProductsClient:
    return current_app.extensions["products_client"]


def get_stock_service() -> StockService:
    return StockService(db.session, get_products_client())


def get_user_service() -> UserService:
    return UserService(db.session)


def get_catalog() -> Catalog:
    return load_catalog(get_products_client())
