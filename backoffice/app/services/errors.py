"""Domain errors raised by the service layer. Each has a stable machine-readable code."""

from __future__ import annotations


class ServiceError(Exception):
    code = "SERVICE_ERROR"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


# --- Product API ---------------------------------------------------------------------------


class ProductNotFoundError(ServiceError):
    code = "PRODUCT_NOT_FOUND"

    def __init__(self, sku: str):
        super().__init__(f"Product '{sku}' does not exist in the product catalog.")
        self.sku = sku


class ProductAPIUnavailableError(ServiceError):
    """The Product API is down, returned 5xx, or did not answer in time."""

    code = "PRODUCT_API_UNAVAILABLE"

    REASON_MESSAGES = {
        "timeout": "The product catalog did not answer in time. Please try again.",
        "connection": "The product catalog cannot be reached right now. Please try again later.",
        "service_error": "The product catalog is temporarily unavailable. Please try again later.",
    }

    def __init__(self, reason: str, status_code: int | None = None):
        super().__init__(self.REASON_MESSAGES.get(reason, self.REASON_MESSAGES["service_error"]))
        self.reason = reason
        self.status_code = status_code


class ProductAPIError(ServiceError):
    """The Product API answered with something we do not understand (unexpected status/body)."""

    code = "PRODUCT_API_ERROR"


# --- Stock ---------------------------------------------------------------------------------


class InvalidQuantityError(ServiceError):
    code = "INVALID_QUANTITY"


class InvalidSKUError(ServiceError):
    code = "INVALID_SKU"


class BranchNotFoundError(ServiceError):
    code = "BRANCH_NOT_FOUND"

    def __init__(self, branch_id):
        super().__init__(f"Branch {branch_id!r} does not exist.")
        self.branch_id = branch_id


class ProductDiscontinuedError(ServiceError):
    code = "PRODUCT_DISCONTINUED"

    def __init__(self, sku: str):
        super().__init__(
            f"Product '{sku}' is discontinued: stock can be withdrawn but not added."
        )
        self.sku = sku


class StockNotFoundError(ServiceError):
    code = "STOCK_NOT_FOUND"

    def __init__(self, branch_id: int, sku: str):
        super().__init__(f"Branch {branch_id} has no stock record for '{sku}'.")
        self.branch_id = branch_id
        self.sku = sku


class InsufficientStockError(ServiceError):
    code = "INSUFFICIENT_STOCK"

    def __init__(self, sku: str, available: int, requested: int):
        super().__init__(
            f"Not enough stock for '{sku}': {available} available, {requested} requested."
        )
        self.sku = sku
        self.available = available
        self.requested = requested


class StockPermissionError(ServiceError):
    code = "FORBIDDEN"


# --- Users (admin) -------------------------------------------------------------------------


class UserNotFoundError(ServiceError):
    code = "USER_NOT_FOUND"

    def __init__(self, user_id):
        super().__init__(f"User {user_id!r} does not exist.")
        self.user_id = user_id


class InvalidUsernameError(ServiceError):
    code = "INVALID_USERNAME"


class UsernameTakenError(ServiceError):
    code = "USERNAME_TAKEN"

    def __init__(self, username: str):
        super().__init__(f"Username '{username}' is already used (deleted users keep their name).")
        self.username = username


class InvalidPasswordError(ServiceError):
    code = "INVALID_PASSWORD"


class AdminProtectedError(ServiceError):
    """The admin account cannot be deleted, given a branch, or duplicated."""

    code = "ADMIN_PROTECTED"


class UserDeletedError(ServiceError):
    code = "USER_DELETED"

    def __init__(self, username: str):
        super().__init__(f"User '{username}' is deleted: restore it first.")


class UserNotDeletedError(ServiceError):
    code = "USER_NOT_DELETED"

    def __init__(self, username: str):
        super().__init__(f"User '{username}' is not deleted.")
