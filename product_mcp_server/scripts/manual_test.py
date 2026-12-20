"""Manual test of every MCP tool against the running server (Streamable HTTP).

Usage (from product_mcp_server/, with `docker compose up -d` running):

    python scripts/manual_test.py                      # all cases with the Product API up
    python scripts/manual_test.py --api-down           # also stop the API container, test, start it again
    python scripts/manual_test.py --url http://localhost:8002/mcp --full

Prints each case as Markdown: the tool, the input and the actual output (long lists are cut to
3 entries unless --full). docs/MCP_MANUAL_TESTS.md was produced from this output.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path

import httpx
from mcp import Client

PROJECT_ROOT = Path(__file__).resolve().parents[2]

CASES_API_UP = [
    ("1. List products (first page)", "list_products", {"limit": 5}),
    ("2. List products by category", "list_products", {"category": "Laptops", "include_discontinued": True}),
    ("3. Product details, valid SKU", "get_product", {"sku": "HB-LAP-1001"}),
    ("4. Product details, wrong SKU", "get_product", {"sku": "HB-NOPE-0000"}),
    ("5. Product details, invalid input", "get_product", {"sku": "laptop"}),
    ("6. Discontinued product", "get_product", {"sku": "HB-OLD-1301"}),
    ("7. Search by name", "search_products", {"query": "wireless mouse"}),
    ("8. Search by category", "search_products", {"query": "Storage"}),
    ("9. List branches", "list_branches", {}),
    ("10. Stock of a branch (by name)", "get_stock_by_branch", {"branch": "Riyadh Center"}),
    ("11. Stock of an unknown branch", "get_stock_by_branch", {"branch": "Mecca"}),
    ("12. Branches that have a product", "find_branches_with_product", {"sku": "HB-KBD-4101"}),
    ("13. Order: 3x HB-LAP-1001 + 2x HB-MON-2101 + 4x HB-KBD-4101", "find_branches_for_order",
     {"items": [{"sku": "HB-LAP-1001", "quantity": 3}, {"sku": "HB-MON-2101", "quantity": 2},
                {"sku": "HB-KBD-4101", "quantity": 4}]}),
    ("14. Order no single branch can fill", "find_branches_for_order",
     {"items": [{"sku": "HB-LAP-1001", "quantity": 6}, {"sku": "HB-SSD-7101", "quantity": 2}]}),
    ("15. Order larger than all stock", "find_branches_for_order",
     {"items": [{"sku": "HB-LAP-1001", "quantity": 50}]}),
    ("16. Order with invalid quantity", "find_branches_for_order",
     {"items": [{"sku": "HB-LAP-1001", "quantity": 0}]}),
]

CASES_API_DOWN = [
    ("17. API down: list products", "list_products", {}),
    ("18. API down: product details", "get_product", {"sku": "HB-LAP-1001"}),
    ("19. API down: search", "search_products", {"query": "mouse"}),
    ("20. API down: stock still works", "get_stock_by_branch", {"branch": "1"}),
    ("21. API down: order plan still works", "find_branches_for_order",
     {"items": [{"sku": "HB-KBD-4101", "quantity": 2}]}),
]

LIST_KEYS = ("products", "branches", "items", "allocation", "single_branch_options", "closest_branches")


def shorten(value, full: bool):
    if full:
        return value
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if key in LIST_KEYS and isinstance(item, list) and len(item) > 3:
                out[key] = [shorten(x, full) for x in item[:3]] + [f"... {len(item) - 3} more"]
            else:
                out[key] = shorten(item, full)
        return out
    if isinstance(value, list):
        return [shorten(x, full) for x in value]
    return value


async def run_cases(url: str, cases, full: bool) -> int:
    failures = 0
    async with Client(url) as client:
        for title, tool, args in cases:
            started = time.perf_counter()
            result = await client.call_tool(tool, args)
            elapsed = (time.perf_counter() - started) * 1000
            data = result.structured_content
            if data is None:  # SDK-level error (e.g. arguments of the wrong type)
                data = {"text": result.content[0].text if result.content else ""}
            print(f"### {title}\n")
            print(f"`{tool}` · isError={str(result.is_error).lower()} · {elapsed:.0f} ms\n")
            print("Input:\n```json\n" + json.dumps(args, ensure_ascii=False) + "\n```\n")
            print("Output:\n```json\n" + json.dumps(shorten(data, full), ensure_ascii=False, indent=2) + "\n```\n")
    return failures


def compose(*args: str) -> None:
    subprocess.run(["docker", "compose", *args], cwd=PROJECT_ROOT, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def wait_api_healthy(timeout: float = 60) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if httpx.get("http://localhost:5001/health", timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(1)
    raise SystemExit("Product API did not come back: run `docker compose start external-products-api`.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:8002/mcp")
    parser.add_argument("--api-down", action="store_true", help="also stop the Product API container and test")
    parser.add_argument("--full", action="store_true", help="do not shorten long lists")
    args = parser.parse_args()

    try:
        httpx.get(args.url.rsplit("/mcp", 1)[0] + "/health", timeout=3).raise_for_status()
    except httpx.HTTPError as exc:
        print(f"MCP server not reachable at {args.url} ({exc}). Run `docker compose up -d`.", file=sys.stderr)
        return 2

    print(f"## Product API up · {args.url}\n")
    asyncio.run(run_cases(args.url, CASES_API_UP, args.full))

    if args.api_down:
        print("## Product API down (`docker compose stop external-products-api`)\n")
        compose("stop", "external-products-api")
        try:
            asyncio.run(run_cases(args.url, CASES_API_DOWN, args.full))
        finally:
            compose("start", "external-products-api")
            wait_api_healthy()
            print("_Product API started again (`docker compose start external-products-api`)._\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
