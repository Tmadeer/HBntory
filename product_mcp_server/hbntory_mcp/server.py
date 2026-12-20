"""MCP server (official Python SDK, MCPServer = the v2 name of FastMCP) over Streamable HTTP.

Run:  python -m hbntory_mcp.server        ->  http://<MCP_HOST>:<MCP_PORT>/mcp   (default port 8002)
"""

from __future__ import annotations

from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations
from pydantic import Field
from starlette.requests import Request
from starlette.responses import JSONResponse

from .config import Settings
from .errors import ToolFailure
from .products import ProductApi, ProductTools
from .schemas import (
    BranchList,
    BranchStock,
    LowStockResult,
    OrderItem,
    OrderPlan,
    ProductAvailability,
    ProductDetails,
    ProductList,
    ProductSearchResult,
)
from .stock import StockRepository, StockTools, make_engine

INSTRUCTIONS = """\
HBntory: read-only data about a retail company with several branches.
- Product data (name, price, category, ...) comes from the product catalog tools.
- Stock (which branch has how many units) comes from the stock tools. Quantities are per branch.
- Products are identified by SKU (e.g. HB-LAP-1001). Turn product names into SKUs with search_products.
- For "which branch should I visit for X, Y and Z" use find_branches_for_order: it does the math.
- When a tool returns {"error": ...}, say the information is not available; never invent data.
"""

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)


def build_server(products: ProductTools, stock: StockTools) -> MCPServer:
    server = MCPServer(name="hbntory-products", title="HBntory Products & Stock", instructions=INSTRUCTIONS,
                       version="1.0.0")

    # --- product tools ----------------------------------------------------------------------

    @server.tool(annotations=READ_ONLY)
    async def list_products(
        category: Annotated[str | None, Field(description="Exact category name, e.g. 'Laptops'")] = None,
        query: Annotated[str | None, Field(description="Text to match in name, SKU, description or tags")] = None,
        include_discontinued: Annotated[bool, Field(description="Also return discontinued products")] = False,
        limit: Annotated[int, Field(description="Page size, 1-100")] = 20,
        offset: Annotated[int, Field(description="Number of products to skip (pagination), >= 0")] = 0,
    ) -> ProductList:
        """List catalog products with optional filters. Returns sku, name, category, brand, unit_price,
        currency and discontinued for each product, plus count and pagination (next_offset)."""
        try:
            return await products.list_products(category, query, include_discontinued, limit, offset)
        except ToolFailure as failure:
            return failure.to_result()

    @server.tool(annotations=READ_ONLY)
    async def get_product(
        sku: Annotated[str, Field(description="Product SKU, e.g. 'HB-LAP-1001'")],
    ) -> ProductDetails:
        """Full details of one product by SKU (includes discontinued products).
        Returns error product_not_found if the SKU does not exist."""
        try:
            return await products.get_product(sku)
        except ToolFailure as failure:
            return failure.to_result()

    @server.tool(annotations=READ_ONLY)
    async def search_products(
        query: Annotated[str, Field(description="Words from the customer: a product name, SKU or category")],
        include_discontinued: Annotated[bool, Field(description="Also match discontinued products")] = False,
    ) -> ProductSearchResult:
        """Find products by name, SKU, category or brand, to turn the customer's words into SKUs.
        Best matches first. If several products match, ask the customer which one they mean."""
        try:
            return await products.search_products(query, include_discontinued)
        except ToolFailure as failure:
            return failure.to_result()

    # --- stock tools ------------------------------------------------------------------------

    @server.tool(annotations=READ_ONLY)
    async def list_branches() -> BranchList:
        """All branches of the company (id, name, location)."""
        try:
            return await stock.list_branches()
        except ToolFailure as failure:
            return failure.to_result()

    @server.tool(annotations=READ_ONLY)
    async def get_stock_by_branch(
        branch: Annotated[str, Field(description="Branch id (e.g. '1') or name (e.g. 'Riyadh Center')")],
    ) -> BranchStock:
        """Products in stock at one branch (quantity > 0): SKU and quantity only.
        Use list_products or get_product to get product names."""
        try:
            return await stock.get_stock_by_branch(branch)
        except ToolFailure as failure:
            return failure.to_result()

    @server.tool(annotations=READ_ONLY)
    async def get_low_stock(
        branch: Annotated[str, Field(description="Branch id (e.g. '1') or name (e.g. 'Riyadh Center')")],
        threshold: Annotated[int, Field(description="List products with a quantity below this number (1 to 100)")] = 3,
    ) -> LowStockResult:
        """Products running low at one branch: quantity above 0 and below `threshold`, lowest first.
        Use for questions like 'what is running low / running out in the Riyadh branch?'.
        Returns SKU and quantity only: use list_products or get_product to get product names."""
        try:
            return await stock.get_low_stock(branch, threshold)
        except ToolFailure as failure:
            return failure.to_result()

    @server.tool(annotations=READ_ONLY)
    async def find_branches_with_product(
        sku: Annotated[str, Field(description="Product SKU, e.g. 'HB-KBD-4101'")],
    ) -> ProductAvailability:
        """Which branches have this product in stock, and how many units each.
        An empty list means no branch has it in stock (use get_product to check the SKU exists)."""
        try:
            return await stock.find_branches_with_product(sku)
        except ToolFailure as failure:
            return failure.to_result()

    @server.tool(annotations=READ_ONLY)
    async def find_branches_for_order(
        items: Annotated[list[OrderItem], Field(description="What the customer wants: [{sku, quantity}, ...]")],
    ) -> OrderPlan:
        """Which branch to visit for a multi-product order. Returns branches that have everything; if none,
        the fewest branches that together cover the order (with who supplies what), the closest single
        branches and any shortfall. All quantities are computed by the server: relay `summary`."""
        try:
            return await stock.find_branches_for_order(items)
        except ToolFailure as failure:
            return failure.to_result()

    # --- health -----------------------------------------------------------------------------

    @server.custom_route("/health", methods=["GET"])
    async def health(_request: Request) -> JSONResponse:
        # Liveness of the MCP server itself; dependencies are reported by the tools' errors.
        return JSONResponse({"status": "ok", "service": "product-mcp-server"})

    return server


def create_from_settings(settings: Settings) -> MCPServer:
    api = ProductApi(settings.product_api_url, settings.api_connect_timeout, settings.api_read_timeout,
                     settings.api_retries)
    repo = StockRepository(make_engine(settings.database_url, settings.db_connect_timeout))
    return build_server(ProductTools(api), StockTools(repo))


def main() -> None:
    settings = Settings.from_env()
    server = create_from_settings(settings)
    server.run(
        "streamable-http",
        host=settings.host,
        port=settings.port,
        streamable_http_path=settings.path,
        stateless_http=True,   # every tool call stands alone: no session to lose on restart
        json_response=True,    # plain JSON responses (no SSE stream needed for these tools)
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=settings.allowed_hosts
        ),
    )


if __name__ == "__main__":
    main()
