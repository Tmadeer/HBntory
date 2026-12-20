# HBntory: الاختبار اليدوي للـProduct MCP Server

> دليل الاختبار اليدوي المطلوب في Task 4. كل المخرجات أدناه **فعلية**، من تشغيل يوم 2026-12-18 على Docker الحقيقي (PostgreSQL + Product API + الـMCP server في container).
> الشرح في [MCP.md](MCP.md).

## البيئة

| العنصر | القيمة |
|---|---|
| الـMCP server | container `product_mcp_server`، صورة `hbntory/product-mcp-server:local`، Python 3.12، `mcp` 2.3 |
| العنوان | `http://localhost:8002/mcp` (Streamable HTTP، stateless، JSON responses) |
| الـProduct API | `external-products-api` (commit `08497b1`)، داخل compose على `http://external-products-api:5000` |
| قاعدة البيانات | PostgreSQL 16، بحساب `hbntory_readonly` |
| العميل | `product_mcp_server/scripts/manual_test.py` (عميل MCP رسمي: `mcp.Client` عبر HTTP) |
| البيانات | بيانات الـseed بعد تجارب Task 3 (في Riyadh Center: `HB-MON-2101` = 2، و`HB-MSE-4201` = 1) |

## الخطوات

1. شغّل الخدمات وتأكد أنها `healthy`:

   ```powershell
   docker compose up -d --build
   ```

   ```powershell
   docker compose ps
   ```

2. من داخل `product_mcp_server/` (بعد تثبيت المكتبات، انظر [MCP.md](MCP.md#6-التشغيل-والاتصال)):

   ```powershell
   .\.venv\Scripts\python.exe scripts\manual_test.py --api-down
   ```

   الخيار `--api-down` يشغّل الحالات 1 إلى 16 والـAPI يعمل، ثم ينفّذ `docker compose stop external-products-api`، ويشغّل الحالات 17 إلى 21، ثم ينفّذ `docker compose start external-products-api` وينتظر حتى يعود.

3. بديل تفاعلي: MCP Inspector (يحتاج Node.js):

   ```powershell
   npx @modelcontextprotocol/inspector
   ```

   اختر Transport = **Streamable HTTP**، وURL = `http://localhost:8002/mcp`، ثم Connect ← Tools ← List Tools، ونفّذ أي أداة بنفس المدخلات أدناه.

## ملخص النتائج

| # | الحالة | الأداة | النتيجة | الحكم |
|---|---|---|---|---|
| 1 | عرض المنتجات | `list_products` | 39 منتجاً (بدون المتوقف)، pagination: `next_offset=5` | ✅ |
| 2 | فلتر بالتصنيف | `list_products` | `Laptops`: منتجان | ✅ |
| 3 | تفاصيل منتج صحيح | `get_product` | `HB-LAP-1001` كاملاً، بدون بيانات اتصال المورّد | ✅ |
| 4 | SKU غلط | `get_product` | `product_not_found` (`retryable=false`) | ✅ |
| 5 | مدخل غير صالح | `get_product` | `invalid_input` مع توجيه لـ`search_products` | ✅ |
| 6 | منتج متوقف | `get_product` | `HB-OLD-1301` بـ`discontinued: true` | ✅ |
| 7 | بحث بالاسم | `search_products` | "wireless mouse" ← `HB-MSE-4201` | ✅ |
| 8 | بحث بالتصنيف | `search_products` | "Storage" ← 4 منتجات | ✅ |
| 9 | الفروع | `list_branches` | 3 فروع | ✅ |
| 10 | مخزون فرع | `get_stock_by_branch` | Riyadh Center: 4 منتجات (الكمية > 0) | ✅ |
| 11 | فرع غير موجود | `get_stock_by_branch` | `branch_not_found` مع قائمة الفروع الصحيحة | ✅ |
| 12 | فروع منتج | `find_branches_with_product` | `HB-KBD-4101`: 3 فروع، المجموع 14 | ✅ |
| 13 | **الطلب 3×LAP + 2×MON + 4×KBD** | `find_branches_for_order` | **Riyadh Center** يغطي كل شيء | ✅ |
| 14 | طلب لا يغطيه فرع واحد | `find_branches_for_order` | فرعان: Riyadh (5 LAP) + Jeddah (1 LAP + 2 SSD) | ✅ |
| 15 | طلب أكبر من كل المخزون | `find_branches_for_order` | `unavailable_items`: المتوفر 7 من 50 | ✅ |
| 16 | كمية 0 | `find_branches_for_order` | `invalid_input` | ✅ |
| 17 | الـAPI متوقف | `list_products` | `product_api_unavailable` (`retryable=true`) خلال ~2 ث | ✅ |
| 18 | الـAPI متوقف | `get_product` | `product_api_unavailable` | ✅ |
| 19 | الـAPI متوقف | `search_products` | `product_api_unavailable` | ✅ |
| 20 | الـAPI متوقف | `get_stock_by_branch` | **يعمل** (المخزون من الـDB) | ✅ |
| 21 | الـAPI متوقف | `find_branches_for_order` | **يعمل** | ✅ |

**مشكلة اكتشفها الاختبار اليدوي وصُلّحت:** في أول تشغيل، رجعت الحالات 17 إلى 19 بالكود `product_api_timeout` ورسالة "did not answer within 5 s". السبب أن الـcontainer الموقوف يجعل **الاتصال** نفسه ينتهي بعد ثانيتين (`httpx.ConnectTimeout`)، والكود كان يعامل كل أنواع الـtimeout كبطء. صار `ConnectTimeout` يُعامل كـ`product_api_unavailable` ("no connection within 2 s")، و`ReadTimeout` فقط هو `product_api_timeout`. أُعيد بناء الـcontainer وأُعيد الاختبار، والنتائج أدناه بعد الإصلاح. أُضيف اختبار unit للحالة (`connect_timeout`).

**حالات لا يمكن تشغيلها عبر الأدوات (بقصد):**

- **503 بـ`force_error=true`** و**البطء بـ`simulate_delay_ms`**: الأدوات لا تقبل هذه المفاتيح ولا ترسلها أبداً، فلا يستطيع الـAI تشغيلها. لذلك تُختبر في pytest:
  - unit: 503 ← `product_api_unavailable` بعد إعادة محاولة واحدة، و`ReadTimeout` ← `product_api_timeout`.
  - integration على الـAPI الحقيقي (`test_real_slow_api_within_and_beyond_timeout`): تأخير 2000ms مع timeout 5 ثوانٍ ينجح، وتأخير 2500ms مع timeout ثانية واحدة يعطي `product_api_timeout`.
- **قاعدة البيانات متوقفة**: مغطاة في unit tests (`database_unavailable` لكل أدوات المخزون).

## المخرجات الفعلية

القوائم الطويلة مختصرة إلى أول 3 عناصر (`"... N more"`). للمخرجات الكاملة: `--full`.

﻿## Product API up · http://localhost:8002/mcp

### 1. List products (first page)

`list_products` · isError=false · 254 ms

Input:
```json
{"limit": 5}
```

Output:
```json
{
  "count": 39,
  "limit": 5,
  "offset": 0,
  "has_more": true,
  "next_offset": 5,
  "products": [
    {
      "sku": "HB-MON-2102",
      "name": "24 inch Compact Monitor",
      "category": "Displays",
      "brand": "LabForge",
      "unit_price": 169.99,
      "currency": "USD",
      "discontinued": false
    },
    {
      "sku": "HB-MON-2101",
      "name": "27 inch Lab Monitor",
      "category": "Displays",
      "brand": "LabForge",
      "unit_price": 229.5,
      "currency": "USD",
      "discontinued": false
    },
    {
      "sku": "HB-SWT-6201",
      "name": "8-Port Managed Switch",
      "category": "Networking",
      "brand": "OpsReady",
      "unit_price": 89.0,
      "currency": "USD",
      "discontinued": false
    },
    "... 2 more"
  ]
}
```

### 2. List products by category

`list_products` · isError=false · 49 ms

Input:
```json
{"category": "Laptops", "include_discontinued": true}
```

Output:
```json
{
  "count": 2,
  "limit": 20,
  "offset": 0,
  "has_more": false,
  "next_offset": null,
  "products": [
    {
      "sku": "HB-LAP-1001",
      "name": "Holberton Student Laptop 14",
      "category": "Laptops",
      "brand": "Holberton",
      "unit_price": 799.0,
      "currency": "USD",
      "discontinued": false
    },
    {
      "sku": "HB-LAP-1002",
      "name": "Holberton Student Laptop 16",
      "category": "Laptops",
      "brand": "Holberton",
      "unit_price": 999.0,
      "currency": "USD",
      "discontinued": false
    }
  ]
}
```

### 3. Product details, valid SKU

`get_product` · isError=false · 68 ms

Input:
```json
{"sku": "HB-LAP-1001"}
```

Output:
```json
{
  "sku": "HB-LAP-1001",
  "name": "Holberton Student Laptop 14",
  "category": "Laptops",
  "brand": "Holberton",
  "unit_price": 799.0,
  "currency": "USD",
  "discontinued": false,
  "description": "Training catalog item for HBntory integration: holberton student laptop 14.",
  "supplier_name": "Holberton Tools Co.",
  "tags": [
    "student",
    "portable",
    "linux-ready"
  ],
  "weight_kg": 1.35,
  "updated_at": "2026-05-22T12:00:00Z"
}
```

### 4. Product details, wrong SKU

`get_product` · isError=true · 53 ms

Input:
```json
{"sku": "HB-NOPE-0000"}
```

Output:
```json
{
  "error": {
    "code": "product_not_found",
    "message": "No product with SKU 'HB-NOPE-0000' exists in the catalog. Tell the customer it was not found; use search_products to look for similar names.",
    "retryable": false
  }
}
```

### 5. Product details, invalid input

`get_product` · isError=true · 47 ms

Input:
```json
{"sku": "laptop"}
```

Output:
```json
{
  "error": {
    "code": "invalid_input",
    "message": "'laptop' is not a valid SKU (expected a code like 'HB-LAP-1001'). If the customer gave a product name, call search_products first.",
    "retryable": false
  }
}
```

### 6. Discontinued product

`get_product` · isError=false · 52 ms

Input:
```json
{"sku": "HB-OLD-1301"}
```

Output:
```json
{
  "sku": "HB-OLD-1301",
  "name": "Legacy VGA Adapter",
  "category": "Accessories",
  "brand": "OpsReady",
  "unit_price": 15.99,
  "currency": "USD",
  "discontinued": true,
  "description": "Training catalog item for HBntory integration: legacy vga adapter.",
  "supplier_name": "OpsReady Warehouse",
  "tags": [
    "legacy",
    "adapter",
    "vga"
  ],
  "weight_kg": 0.08,
  "updated_at": "2026-05-22T12:00:00Z"
}
```

### 7. Search by name

`search_products` · isError=false · 67 ms

Input:
```json
{"query": "wireless mouse"}
```

Output:
```json
{
  "query": "wireless mouse",
  "count": 1,
  "products": [
    {
      "sku": "HB-MSE-4201",
      "name": "Wireless Mouse",
      "category": "Accessories",
      "brand": "Campus",
      "unit_price": 24.99,
      "currency": "USD",
      "discontinued": false
    }
  ]
}
```

### 8. Search by category

`search_products` · isError=false · 53 ms

Input:
```json
{"query": "Storage"}
```

Output:
```json
{
  "query": "Storage",
  "count": 4,
  "products": [
    {
      "sku": "HB-SSD-7101",
      "name": "External SSD 1TB",
      "category": "Storage",
      "brand": "LabForge",
      "unit_price": 99.99,
      "currency": "USD",
      "discontinued": false
    },
    {
      "sku": "HB-SSD-7102",
      "name": "External SSD 2TB",
      "category": "Storage",
      "brand": "LabForge",
      "unit_price": 159.99,
      "currency": "USD",
      "discontinued": false
    },
    {
      "sku": "HB-USB-7202",
      "name": "USB Drive 128GB",
      "category": "Storage",
      "brand": "Campus",
      "unit_price": 14.99,
      "currency": "USD",
      "discontinued": false
    },
    "... 1 more"
  ]
}
```

### 9. List branches

`list_branches` · isError=false · 89 ms

Input:
```json
{}
```

Output:
```json
{
  "count": 3,
  "branches": [
    {
      "branch_id": 3,
      "name": "Dammam Waterfront",
      "location": "Dammam"
    },
    {
      "branch_id": 2,
      "name": "Jeddah Corniche",
      "location": "Jeddah"
    },
    {
      "branch_id": 1,
      "name": "Riyadh Center",
      "location": "Riyadh"
    }
  ]
}
```

### 10. Stock of a branch (by name)

`get_stock_by_branch` · isError=false · 71 ms

Input:
```json
{"branch": "Riyadh Center"}
```

Output:
```json
{
  "branch": {
    "branch_id": 1,
    "name": "Riyadh Center",
    "location": "Riyadh"
  },
  "count": 4,
  "items": [
    {
      "sku": "HB-KBD-4101",
      "quantity": 10
    },
    {
      "sku": "HB-LAP-1001",
      "quantity": 5
    },
    {
      "sku": "HB-MON-2101",
      "quantity": 2
    },
    "... 1 more"
  ]
}
```

### 11. Stock of an unknown branch

`get_stock_by_branch` · isError=true · 55 ms

Input:
```json
{"branch": "Mecca"}
```

Output:
```json
{
  "error": {
    "code": "branch_not_found",
    "message": "No branch matches 'Mecca'. Existing branches: Dammam Waterfront (id 3), Jeddah Corniche (id 2), Riyadh Center (id 1).",
    "retryable": false
  }
}
```

### 12. Branches that have a product

`find_branches_with_product` · isError=false · 66 ms

Input:
```json
{"sku": "HB-KBD-4101"}
```

Output:
```json
{
  "sku": "HB-KBD-4101",
  "total_quantity": 14,
  "branch_count": 3,
  "branches": [
    {
      "branch_id": 1,
      "name": "Riyadh Center",
      "location": "Riyadh",
      "quantity": 10
    },
    {
      "branch_id": 2,
      "name": "Jeddah Corniche",
      "location": "Jeddah",
      "quantity": 3
    },
    {
      "branch_id": 3,
      "name": "Dammam Waterfront",
      "location": "Dammam",
      "quantity": 1
    }
  ]
}
```

### 13. Order: 3x HB-LAP-1001 + 2x HB-MON-2101 + 4x HB-KBD-4101

`find_branches_for_order` · isError=false · 90 ms

Input:
```json
{"items": [{"sku": "HB-LAP-1001", "quantity": 3}, {"sku": "HB-MON-2101", "quantity": 2}, {"sku": "HB-KBD-4101", "quantity": 4}]}
```

Output:
```json
{
  "requested": [
    {
      "sku": "HB-LAP-1001",
      "quantity": 3
    },
    {
      "sku": "HB-MON-2101",
      "quantity": 2
    },
    {
      "sku": "HB-KBD-4101",
      "quantity": 4
    }
  ],
  "single_branch_available": true,
  "single_branch_options": [
    {
      "branch": {
        "branch_id": 1,
        "name": "Riyadh Center",
        "location": "Riyadh"
      },
      "covers_all": true,
      "items": [
        {
          "sku": "HB-LAP-1001",
          "requested": 3,
          "available": 5,
          "missing": 0
        },
        {
          "sku": "HB-MON-2101",
          "requested": 2,
          "available": 2,
          "missing": 0
        },
        {
          "sku": "HB-KBD-4101",
          "requested": 4,
          "available": 10,
          "missing": 0
        }
      ],
      "missing_units": 0
    }
  ],
  "multi_branch_plan": null,
  "closest_branches": [],
  "unavailable_items": [],
  "summary": "These branches have the whole order: Riyadh Center."
}
```

### 14. Order no single branch can fill

`find_branches_for_order` · isError=false · 56 ms

Input:
```json
{"items": [{"sku": "HB-LAP-1001", "quantity": 6}, {"sku": "HB-SSD-7101", "quantity": 2}]}
```

Output:
```json
{
  "requested": [
    {
      "sku": "HB-LAP-1001",
      "quantity": 6
    },
    {
      "sku": "HB-SSD-7101",
      "quantity": 2
    }
  ],
  "single_branch_available": false,
  "single_branch_options": [],
  "multi_branch_plan": {
    "branch_count": 2,
    "branches": [
      {
        "branch_id": 2,
        "name": "Jeddah Corniche",
        "location": "Jeddah"
      },
      {
        "branch_id": 1,
        "name": "Riyadh Center",
        "location": "Riyadh"
      }
    ],
    "allocation": [
      {
        "branch": {
          "branch_id": 1,
          "name": "Riyadh Center",
          "location": "Riyadh"
        },
        "sku": "HB-LAP-1001",
        "quantity": 5
      },
      {
        "branch": {
          "branch_id": 2,
          "name": "Jeddah Corniche",
          "location": "Jeddah"
        },
        "sku": "HB-LAP-1001",
        "quantity": 1
      },
      {
        "branch": {
          "branch_id": 2,
          "name": "Jeddah Corniche",
          "location": "Jeddah"
        },
        "sku": "HB-SSD-7101",
        "quantity": 2
      }
    ],
    "complete": true
  },
  "closest_branches": [
    {
      "branch": {
        "branch_id": 1,
        "name": "Riyadh Center",
        "location": "Riyadh"
      },
      "covers_all": false,
      "items": [
        {
          "sku": "HB-LAP-1001",
          "requested": 6,
          "available": 5,
          "missing": 1
        },
        {
          "sku": "HB-SSD-7101",
          "requested": 2,
          "available": 0,
          "missing": 2
        }
      ],
      "missing_units": 3
    },
    {
      "branch": {
        "branch_id": 2,
        "name": "Jeddah Corniche",
        "location": "Jeddah"
      },
      "covers_all": false,
      "items": [
        {
          "sku": "HB-LAP-1001",
          "requested": 6,
          "available": 2,
          "missing": 4
        },
        {
          "sku": "HB-SSD-7101",
          "requested": 2,
          "available": 4,
          "missing": 0
        }
      ],
      "missing_units": 4
    },
    {
      "branch": {
        "branch_id": 3,
        "name": "Dammam Waterfront",
        "location": "Dammam"
      },
      "covers_all": false,
      "items": [
        {
          "sku": "HB-LAP-1001",
          "requested": 6,
          "available": 0,
          "missing": 6
        },
        {
          "sku": "HB-SSD-7101",
          "requested": 2,
          "available": 15,
          "missing": 0
        }
      ],
      "missing_units": 6
    }
  ],
  "unavailable_items": [],
  "summary": "No single branch has the whole order. The order can be completed by visiting 2 branches: Jeddah Corniche + Riyadh Center (see allocation)."
}
```

### 15. Order larger than all stock

`find_branches_for_order` · isError=false · 62 ms

Input:
```json
{"items": [{"sku": "HB-LAP-1001", "quantity": 50}]}
```

Output:
```json
{
  "requested": [
    {
      "sku": "HB-LAP-1001",
      "quantity": 50
    }
  ],
  "single_branch_available": false,
  "single_branch_options": [],
  "multi_branch_plan": {
    "branch_count": 2,
    "branches": [
      {
        "branch_id": 2,
        "name": "Jeddah Corniche",
        "location": "Jeddah"
      },
      {
        "branch_id": 1,
        "name": "Riyadh Center",
        "location": "Riyadh"
      }
    ],
    "allocation": [
      {
        "branch": {
          "branch_id": 1,
          "name": "Riyadh Center",
          "location": "Riyadh"
        },
        "sku": "HB-LAP-1001",
        "quantity": 5
      },
      {
        "branch": {
          "branch_id": 2,
          "name": "Jeddah Corniche",
          "location": "Jeddah"
        },
        "sku": "HB-LAP-1001",
        "quantity": 2
      }
    ],
    "complete": false
  },
  "closest_branches": [
    {
      "branch": {
        "branch_id": 1,
        "name": "Riyadh Center",
        "location": "Riyadh"
      },
      "covers_all": false,
      "items": [
        {
          "sku": "HB-LAP-1001",
          "requested": 50,
          "available": 5,
          "missing": 45
        }
      ],
      "missing_units": 45
    },
    {
      "branch": {
        "branch_id": 2,
        "name": "Jeddah Corniche",
        "location": "Jeddah"
      },
      "covers_all": false,
      "items": [
        {
          "sku": "HB-LAP-1001",
          "requested": 50,
          "available": 2,
          "missing": 48
        }
      ],
      "missing_units": 48
    },
    {
      "branch": {
        "branch_id": 3,
        "name": "Dammam Waterfront",
        "location": "Dammam"
      },
      "covers_all": false,
      "items": [
        {
          "sku": "HB-LAP-1001",
          "requested": 50,
          "available": 0,
          "missing": 50
        }
      ],
      "missing_units": 50
    }
  ],
  "unavailable_items": [
    {
      "sku": "HB-LAP-1001",
      "requested": 50,
      "available": 7,
      "missing": 43
    }
  ],
  "summary": "No single branch has the whole order. Even all branches together cannot complete the order. Not enough stock anywhere for: HB-LAP-1001: 7 of 50 available in total."
}
```

### 16. Order with invalid quantity

`find_branches_for_order` · isError=true · 49 ms

Input:
```json
{"items": [{"sku": "HB-LAP-1001", "quantity": 0}]}
```

Output:
```json
{
  "error": {
    "code": "invalid_input",
    "message": "quantity for 'HB-LAP-1001' must be a whole number between 1 and 100000.",
    "retryable": false
  }
}
```

## Product API down (`docker compose stop external-products-api`)

### 17. API down: list products

`list_products` · isError=true · 2051 ms

Input:
```json
{}
```

Output:
```json
{
  "error": {
    "code": "product_api_unavailable",
    "message": "The product catalog is unavailable (no connection within 2 s). Tell the customer this information is not available right now; do not guess or invent it.",
    "retryable": true
  }
}
```

### 18. API down: product details

`get_product` · isError=true · 2007 ms

Input:
```json
{"sku": "HB-LAP-1001"}
```

Output:
```json
{
  "error": {
    "code": "product_api_unavailable",
    "message": "The product catalog is unavailable (no connection within 2 s). Tell the customer this information is not available right now; do not guess or invent it.",
    "retryable": true
  }
}
```

### 19. API down: search

`search_products` · isError=true · 2008 ms

Input:
```json
{"query": "mouse"}
```

Output:
```json
{
  "error": {
    "code": "product_api_unavailable",
    "message": "The product catalog is unavailable (no connection within 2 s). Tell the customer this information is not available right now; do not guess or invent it.",
    "retryable": true
  }
}
```

### 20. API down: stock still works

`get_stock_by_branch` · isError=false · 77 ms

Input:
```json
{"branch": "1"}
```

Output:
```json
{
  "branch": {
    "branch_id": 1,
    "name": "Riyadh Center",
    "location": "Riyadh"
  },
  "count": 4,
  "items": [
    {
      "sku": "HB-KBD-4101",
      "quantity": 10
    },
    {
      "sku": "HB-LAP-1001",
      "quantity": 5
    },
    {
      "sku": "HB-MON-2101",
      "quantity": 2
    },
    "... 1 more"
  ]
}
```

### 21. API down: order plan still works

`find_branches_for_order` · isError=false · 91 ms

Input:
```json
{"items": [{"sku": "HB-KBD-4101", "quantity": 2}]}
```

Output:
```json
{
  "requested": [
    {
      "sku": "HB-KBD-4101",
      "quantity": 2
    }
  ],
  "single_branch_available": true,
  "single_branch_options": [
    {
      "branch": {
        "branch_id": 2,
        "name": "Jeddah Corniche",
        "location": "Jeddah"
      },
      "covers_all": true,
      "items": [
        {
          "sku": "HB-KBD-4101",
          "requested": 2,
          "available": 3,
          "missing": 0
        }
      ],
      "missing_units": 0
    },
    {
      "branch": {
        "branch_id": 1,
        "name": "Riyadh Center",
        "location": "Riyadh"
      },
      "covers_all": true,
      "items": [
        {
          "sku": "HB-KBD-4101",
          "requested": 2,
          "available": 10,
          "missing": 0
        }
      ],
      "missing_units": 0
    }
  ],
  "multi_branch_plan": null,
  "closest_branches": [],
  "unavailable_items": [],
  "summary": "These branches have the whole order: Jeddah Corniche, Riyadh Center."
}
```

_Product API started again (`docker compose start external-products-api`)._

