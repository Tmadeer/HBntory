"""Fixed output shapes of every tool (published to the client as outputSchema)."""

from __future__ import annotations

from pydantic import BaseModel, Field


# --- products -------------------------------------------------------------------------------


class ProductSummary(BaseModel):
    sku: str = Field(description="Product identifier, e.g. HB-LAP-1001")
    name: str
    category: str | None = None
    brand: str | None = None
    unit_price: float | None = None
    currency: str | None = None
    discontinued: bool = False


class ProductDetails(ProductSummary):
    description: str | None = None
    supplier_name: str | None = None
    tags: list[str] = Field(default_factory=list)
    weight_kg: float | None = None
    updated_at: str | None = None


class ProductList(BaseModel):
    count: int = Field(description="Total number of matching products (all pages)")
    limit: int
    offset: int
    has_more: bool
    next_offset: int | None = Field(description="Pass as offset to get the next page; null on the last page")
    products: list[ProductSummary]


class ProductSearchResult(BaseModel):
    query: str
    count: int
    products: list[ProductSummary] = Field(description="Best matches first (exact SKU, then SKU, name, category)")


# --- stock ----------------------------------------------------------------------------------


class Branch(BaseModel):
    branch_id: int
    name: str
    location: str | None = None


class BranchList(BaseModel):
    count: int
    branches: list[Branch]


class StockItem(BaseModel):
    sku: str
    quantity: int


class BranchStock(BaseModel):
    branch: Branch
    count: int = Field(description="Number of distinct products with quantity > 0")
    items: list[StockItem] = Field(description="SKU and quantity only; use get_product / list_products for names")
    
class LowStockResult(BaseModel):
    branch: Branch
    threshold: int = Field(description="Products with a quantity below this number are listed")
    count: int = Field(description="Number of products below the threshold (quantity 0 is not counted)")
    items: list[StockItem] = Field(description="Products below the threshold, lowest quantity first. SKU and quantity only (quantity 0 is not listed); use list_products for names")


class BranchQuantity(Branch):
    quantity: int


class ProductAvailability(BaseModel):
    sku: str
    total_quantity: int
    branch_count: int
    branches: list[BranchQuantity] = Field(description="Branches with quantity > 0, largest quantity first")


class OrderItem(BaseModel):
    sku: str = Field(description="Product SKU, e.g. HB-LAP-1001 (use search_products to find it)")
    quantity: int = Field(description="How many units the customer wants (integer >= 1)")


class ItemCoverage(BaseModel):
    sku: str
    requested: int
    available: int
    missing: int


class BranchOption(BaseModel):
    branch: Branch
    covers_all: bool
    items: list[ItemCoverage]
    missing_units: int


class Allocation(BaseModel):
    branch: Branch
    sku: str
    quantity: int


class MultiBranchPlan(BaseModel):
    branch_count: int
    branches: list[Branch]
    allocation: list[Allocation] = Field(description="Which branch supplies how many units of each SKU")
    complete: bool = Field(description="True if these branches together cover the whole order")


class OrderPlan(BaseModel):
    requested: list[OrderItem]
    single_branch_available: bool = Field(description="True if at least one branch has everything")
    single_branch_options: list[BranchOption] = Field(description="Branches that cover the whole order")
    multi_branch_plan: MultiBranchPlan | None = Field(
        description="Fewest branches that together cover the order (or as much as possible); null if one branch is enough"
    )
    closest_branches: list[BranchOption] = Field(description="If no single branch has everything: best partial branches")
    unavailable_items: list[ItemCoverage] = Field(description="Items that all branches together cannot fully supply")
    summary: str = Field(description="Plain-language result computed by the server; safe to relay to the customer")
