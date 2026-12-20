# HBntory: Product MCP Server (Task 4)

> الكود: `product_mcp_server/hbntory_mcp/`. الاختبار اليدوي ونتائجه الفعلية في [MCP_MANUAL_TESTS.md](MCP_MANUAL_TESTS.md).
> القرارات: ADR-003 (Streamable HTTP)، وADR-004 (توسيع الـMCP بأدوات مخزون للقراءة فقط)، وADR-008 (حساب الطلب في الكود) في [DECISIONS.md](DECISIONS.md).

## 1. نظرة عامة

| | |
|---|---|
| المكتبة | Python MCP SDK الرسمي، الإصدار 2.3. في الإصدار 2 تغيّر اسم `FastMCP` إلى `MCPServer` (`from mcp.server.mcpserver import MCPServer`)، ونفس الفكرة: decorators وtype hints وschemas تلقائية |
| الـTransport | Streamable HTTP على `http://<host>:8002/mcp`، بوضع `stateless_http=True` (كل استدعاء مستقل) و`json_response=True` (رد JSON عادي بدون stream) |
| العناوين | من جهازك: `http://localhost:8002/mcp`. داخل compose: `http://product-mcp-server:8002/mcp` |
| الصحة | `GET /health` ← `{"status": "ok", "service": "product-mcp-server"}` |
| المنتجات | الـProduct API (`PRODUCT_API_URL`)، للقراءة فقط |
| المخزون | PostgreSQL بحساب `hbntory_readonly`: صلاحية `SELECT` على `branches` و`stock` فقط، وجلساته read-only افتراضياً |
| الحماية | كل الأدوات عليها `readOnlyHint=true` و`destructiveHint=false`، وحماية DNS rebinding بقائمة `MCP_ALLOWED_HOSTS` |

```text
ai-service ──MCP/HTTP──▶ product_mcp_server ──HTTP──▶ external-products-api   (المنتجات)
                                 └──────── SQL (SELECT فقط) ──▶ db              (branches, stock)
```

## 2. الأدوات

كل أداة لها وصف للـAI، ومدخلات typed (JSON Schema في `inputSchema`)، ومخرجات بشكل ثابت (Pydantic models في `schemas.py` تُنشر كـ`outputSchema`). النتيجة تأتي في `structuredContent`، ونفس الـJSON في `content[0].text`.

### أدوات المنتجات

#### `list_products`

| المدخل | النوع | الافتراضي | الوصف |
|---|---|---|---|
| `category` | string \| null | null | اسم التصنيف بالضبط، مثل `Laptops` |
| `query` | string \| null | null | نص يُبحث عنه في الاسم أو الـSKU أو الوصف أو الـtags |
| `include_discontinued` | bool | false | يشمل المنتجات المتوقفة |
| `limit` | int | 20 | من 1 إلى 100 |
| `offset` | int | 0 | للـpagination |

المخرج `ProductList`: `count` (العدد الكلي)، و`limit`، و`offset`، و`has_more`، و`next_offset`، و`products[]`. كل منتج فيه **فقط**: `sku`، `name`، `category`، `brand`، `unit_price`، `currency`، `discontinued`.

```json
// in
{"category": "Laptops", "include_discontinued": true}
// out
{"count": 2, "limit": 20, "offset": 0, "has_more": false, "next_offset": null,
 "products": [{"sku": "HB-LAP-1001", "name": "Holberton Student Laptop 14", "category": "Laptops",
               "brand": "Holberton", "unit_price": 799.0, "currency": "USD", "discontinued": false}, "..."]}
```

#### `get_product`

| المدخل | النوع | الوصف |
|---|---|---|
| `sku` | string | مثل `HB-LAP-1001`. لا يفرّق بين الحروف الكبيرة والصغيرة، ويُرفض الرقم وحده والنص الحر (`invalid_input`) |

المخرج `ProductDetails`: حقول القائمة + `description`، `supplier_name`، `tags`، `weight_kg`، `updated_at`. يشمل المنتجات المتوقفة. **لا يكشف** بريد المورّد ولا بيانات الاتصال ولا الـ`id` الرقمي.

```json
// in
{"sku": "HB-NOPE-0000"}
// out (isError = true)
{"error": {"code": "product_not_found", "message": "No product with SKU 'HB-NOPE-0000' exists in the catalog. ...", "retryable": false}}
```

#### `search_products`

| المدخل | النوع | الافتراضي | الوصف |
|---|---|---|---|
| `query` | string | (إجباري) | كلام العميل: اسم أو SKU أو تصنيف أو ماركة |
| `include_discontinued` | bool | false | |

يجلب الكتالوج بطلب واحد (`limit=100`) ويرتّب النتائج: SKU مطابق تماماً، ثم SKU يحتوي النص، ثم الاسم، ثم التصنيف المطابق، ثم التصنيف أو الماركة أو الـtags، ثم كل كلمات الاستعلام موجودة في أي حقل، مع قبول صيغة المفرد ("wireless mice" ← mouse، "laptops" ← laptop، أضيفت في Task 5 بعد أن فشل البحث بالجمع في تقييم الـAI). يرجع 20 نتيجة كحد أقصى. استخدمه لتحويل "wireless mouse" إلى `HB-MSE-4201`.

```json
// in
{"query": "wireless mouse"}
// out
{"query": "wireless mouse", "count": 1, "products": [{"sku": "HB-MSE-4201", "name": "Wireless Mouse", "...": "..."}]}
```

> مفاتيح المحاكاة في الـAPI (`force_error`، `simulate_delay_ms`) **غير موجودة** في أي أداة، والكود لا يرسل للـAPI إلا: `category`، `q`، `include_discontinued`، `limit`، `offset` (اختبار `test_only_whitelisted_params_reach_the_api`).

### أدوات المخزون (قراءة فقط)

#### `list_branches`

بدون مدخلات. المخرج `BranchList`: `{"count": 3, "branches": [{"branch_id": 1, "name": "Riyadh Center", "location": "Riyadh"}, ...]}`.

#### `get_stock_by_branch`

| المدخل | النوع | الوصف |
|---|---|---|
| `branch` | string | رقم الفرع (`"1"`) أو اسمه (`"Riyadh Center"`). لا يفرّق بين الحروف الكبيرة والصغيرة، ويقبل جزءاً من الاسم إذا طابق فرعاً واحداً فقط (`"riyadh"`) |

المخرج `BranchStock`: `branch`، و`count`، و`items[]` من `{sku, quantity}`، **الكمية > 0 فقط**. الأسماء غير موجودة عمداً، وتأتي من أدوات المنتجات. إذا لم يُعثر على الفرع: `branch_not_found` ورسالته تذكر الفروع الموجودة.

#### `get_low_stock`

| المدخل | النوع | الوصف |
|---|---|---|
| `branch` | string | مثل `get_stock_by_branch`: رقم الفرع أو اسمه أو جزء منه |
| `threshold` | int، الافتراضي `3` | تظهر المنتجات التي كميتها **أقل** من هذا الرقم. عدد صحيح من 1 إلى 100، وغير ذلك `invalid_input` |

المخرج `LowStockResult`: `branch`، و`threshold`، و`count`، و`items[]` من `{sku, quantity}`.
- **الشرط:** الكمية أكبر من 0 وأقل من `threshold`. فالمنتج الذي كميته صفر لا يظهر، لأنه نفد ولم "يقترب من النفاد".
- **الترتيب:** من الأقل كمية، ثم بالـSKU.
- **الأسماء:** غير موجودة، وتأتي من `list_products`.

الاستعلام في `StockRepository.low_stock_of_branch` (ثابت وبـparameters)، والتحقق من المدخلات في `StockTools.get_low_stock`.

```json
// in
{"branch": "Jeddah", "threshold": 5}
// out
{"branch": {"branch_id": 2, "name": "Jeddah Corniche", "location": "Jeddah"}, "threshold": 5, "count": 3,
 "items": [{"sku": "HB-LAP-1001", "quantity": 2}, {"sku": "HB-KBD-4101", "quantity": 3}, {"sku": "HB-SSD-7101", "quantity": 4}]}
```

#### `find_branches_with_product`

| المدخل | النوع |
|---|---|
| `sku` | string |

المخرج `ProductAvailability`: `sku`، و`total_quantity`، و`branch_count`، و`branches[]` (`branch_id`، `name`، `location`، `quantity`) مرتبة من الأكثر كمية. القائمة الفاضية تعني أنه غير متوفر في أي فرع (ولا تعني أن الـSKU غير موجود، وللتأكد يُستخدم `get_product`).

#### `find_branches_for_order`

| المدخل | النوع | الوصف |
|---|---|---|
| `items` | list of `{sku: string, quantity: int}` | من 1 إلى 20 منتجاً، والكمية من 1 إلى 100000. الـSKU المكرر تُجمع كمياته |

**الخوارزمية (في Python، وليس في الـLLM، حسب ADR-008):**

1. استعلام واحد: كميات المنتجات المطلوبة في كل الفروع.
2. **فرع واحد:** الفروع التي تغطي كل المنتجات بالكميات المطلوبة ← `single_branch_options`.
3. إذا لم يوجد فرع كهذا: **أقل عدد فروع** يغطي الطلب معاً. نجرب كل التوليفات من فرعين صاعداً، ونتوقف عند أول حجم يغطي الطلب كاملاً. وإذا لم يغطه أي حجم، نختار التوليفة الأقل نقصاً. ثم `allocation`: من أي فرع، وكم من كل SKU (الأكثر مخزوناً أولاً) ← `multi_branch_plan`.
4. `closest_branches`: أفضل 3 فروع منفردة (الأقل نقصاً) مع الناقص في كل منها.
5. `unavailable_items`: المنتجات التي لا تكفي حتى لو جُمعت كل الفروع، مع المتوفر والناقص.
6. `summary`: جملة جاهزة محسوبة في الكود، يمكن للـAI نقلها للعميل.

```json
// in
{"items": [{"sku": "HB-LAP-1001", "quantity": 3}, {"sku": "HB-MON-2101", "quantity": 2}, {"sku": "HB-KBD-4101", "quantity": 4}]}
// out (مختصر)
{"single_branch_available": true,
 "single_branch_options": [{"branch": {"branch_id": 1, "name": "Riyadh Center", "location": "Riyadh"}, "covers_all": true,
   "items": [{"sku": "HB-LAP-1001", "requested": 3, "available": 5, "missing": 0}, "..."], "missing_units": 0}],
 "multi_branch_plan": null, "closest_branches": [], "unavailable_items": [],
 "summary": "These branches have the whole order: Riyadh Center."}
```

مثال على طلب يحتاج فرعين (6×LAP + 2×SSD): `multi_branch_plan` = Riyadh Center (5 LAP) + Jeddah Corniche (1 LAP + 2 SSD). المخرجات الكاملة في [MCP_MANUAL_TESTS.md](MCP_MANUAL_TESTS.md).

## 3. معالجة الأخطاء

**لا فشل صامت:** كل خطأ يرجع كنتيجة أداة بـ`isError: true` وبالشكل الثابت:

```json
{"error": {"code": "product_api_unavailable", "message": "...", "retryable": true}}
```

| الكود | متى | `retryable` |
|---|---|---|
| `product_not_found` | الـAPI رجع 404 لهذا الـSKU | false |
| `product_api_unavailable` | 5xx (مثل 503 مع `force_error`)، أو رفض الاتصال، أو لا اتصال خلال ثانيتين (container متوقف)، أو رد غير مفهوم | true |
| `product_api_timeout` | اتصلنا لكن لم يأتِ رد خلال 5 ثوانٍ | true |
| `invalid_input` | SKU غير صالح، كمية ≤ 0، `limit` خارج 1-100، نص أطول من 64 حرفاً، طلب فارغ أو أكثر من 20 منتجاً | false |
| `database_unavailable` | تعذّر الاتصال بـPostgreSQL أو فشل الاستعلام | true |
| `branch_not_found` | لا يوجد فرع بهذا الرقم أو الاسم، أو الاسم الجزئي يطابق أكثر من فرع | false |

**الـtimeouts:** ثانيتان للاتصال، و5 ثوانٍ للقراءة، لأن البطء في الـAPI يصل إلى 3000ms فيبقى تحت الحد. إعادة محاولة واحدة لأخطاء 5xx ورفض الاتصال. لا إعادة محاولة بعد read timeout (كانت ستضاعف انتظار الـagent)، ولا بعد connect timeout.

**رسائل للـAI:** الرسائل مكتوبة لمن يقرأها، أي الـagent. أخطاء التوفر تنتهي بـ"Tell the customer this information is not available right now; do not guess or invent it". وأخطاء المدخلات تقول كيف يصلحها، مثل "If the customer gave a product name, call search_products first". وخطأ الفرع يسرد الفروع الصحيحة.

**عزل الأعطال:** توقف الـAPI لا يوقف أدوات المخزون، وتوقف الـDB لا يوقف أدوات المنتجات (مختبر يدوياً في الحالتين 20 و21، وفي pytest).

> استثناء: إذا أُرسل نوع خاطئ تماماً (مثل `quantity: "abc"`)، يرفضه الـSDK نفسه قبل وصوله للكود، برسالة تحقق نصية و`isError: true`. أما القيم من النوع الصحيح لكن غير المقبولة (0، سالب، SKU غلط) فترجع بالشكل الثابت `invalid_input`.

## 4. لماذا أدوات محددة بدل SQL حر

| أدوات محددة (اخترناها) | SQL حر (مثل أداة `run_query`) |
|---|---|
| الـLLM يختار أداة ويعطي قيماً فقط، والاستعلامات ثابتة ومكتوبة بـSQLAlchemy Core مع parameters | الـLLM يكتب SQL: قد يخطئ في الجداول أو الـjoins، أو يكتب استعلاماً ثقيلاً |
| لا SQL injection: لا يوجد نص SQL يأتي من الخارج | أي prompt injection من العميل قد يتحول إلى استعلام |
| جدول `users` غير معرّف أصلاً في كود الـMCP (اختبار `test_users_table_is_never_declared`)، والحساب لا يملك صلاحية عليه | يعتمد على صلاحيات الحساب فقط |
| الحساب المعقد (الطلب متعدد المنتجات) في Python ومختبر | الـLLM يجمع ويقارن الأرقام بنفسه، وقد يخطئ |
| مخرجات بشكل ثابت (`outputSchema`) يفهمها الـagent | صفوف خام يحتاج الـagent تفسيرها |

ثلاث طبقات حماية للقراءة فقط: (1) الأدوات لا تحتوي أي INSERT أو UPDATE أو DELETE، و(2) حساب `hbntory_readonly` لديه `SELECT` على `branches` و`stock` فقط، و(3) الحساب بـ`default_transaction_read_only = on`.

## 5. هيكل الكود

```text
product_mcp_server/
├── hbntory_mcp/
│   ├── server.py      # MCPServer: تعريف الأدوات الثماني + /health + main()
│   ├── products.py    # ProductApi (httpx async، timeouts، تحويل الأخطاء) + ProductTools
│   ├── stock.py       # StockRepository (استعلامات ثابتة) + StockTools + plan_order (الخوارزمية)
│   ├── schemas.py     # Pydantic models للمخرجات
│   ├── errors.py      # الأكواد والشكل الثابت للخطأ
│   └── config.py      # الإعدادات من environment / .env
├── scripts/manual_test.py
├── tests/             # unit (fake API + SQLite) و integration (Docker الحقيقي)
├── Dockerfile
└── requirements.txt
```

## 6. التشغيل والاتصال

### مع Docker (الطريقة الأساسية)

```powershell
docker compose up -d --build product_mcp_server
```

```powershell
docker compose ps
```

```powershell
curl.exe http://localhost:8002/health
```

الإعدادات في `docker-compose.yml` و`.env`: `PRODUCT_API_URL=http://external-products-api:5000`، و`DB_HOST=db`، و`DB_READONLY_USER` و`DB_READONLY_PASSWORD` و`POSTGRES_DB` من `.env`، و`MCP_HOST_PORT` (الافتراضي 8002).

### محلياً بدون container (للتطوير)

من داخل `product_mcp_server/` (يحتاج منفذ قاعدة البيانات مفتوحاً بملف (`docker-compose.dbport.yml`)، لأنه غير منشور افتراضياً حسب ADR-017. يقرأ الـ`.env` الرئيسي تلقائياً، ويتصل بـ`localhost:5432` و`localhost:5001`):

```powershell
python -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

```powershell
$env:MCP_PORT = "8003"; .\.venv\Scripts\python.exe -m hbntory_mcp.server
```

(منفذ آخر حتى لا يتعارض مع الـcontainer.)

### الاتصال

- **MCP Inspector:** `npx @modelcontextprotocol/inspector` ← Transport: Streamable HTTP ← URL: `http://localhost:8002/mcp`.
- **من Python:**

  ```python
  from mcp import Client
  async with Client("http://localhost:8002/mcp") as client:
      result = await client.call_tool("find_branches_for_order",
                                      {"items": [{"sku": "HB-LAP-1001", "quantity": 3}]})
      print(result.structured_content)
  ```

- **الاختبار اليدوي الكامل:** `.\.venv\Scripts\python.exe scripts\manual_test.py --api-down`

> **عن المنفذ 8002:**
> - **منشور على `127.0.0.1` فقط** (`"127.0.0.1:${MCP_HOST_PORT:-8002}:8002"`): يقبل الاتصال من جهازك فقط، ولا يصل إليه جهاز آخر على الشبكة.
> - **سبب نشره:** التطوير والاختبار اليدوي (MCP Inspector و`manual_test.py`). أما الـ`ai_service` فلا يستخدمه، لأنه يصل إلى الخادم داخل شبكة compose على `http://product-mcp-server:8002/mcp`.
> - **الـendpoint بدون مصادقة:** هذا مقبول لأن المنفذ محلي وكل الأدوات للقراءة فقط.
> - **في بيئة إنتاج حقيقية لا يُفتح للخارج:** تُحذف `ports` من الخدمة، فيبقى داخل شبكة compose فقط. التفاصيل في [ADR-003](DECISIONS.md#adr-003-transport-بين-الـai-service-والـmcp-server-هو-streamable-http).

## 7. الاختبارات

من داخل `product_mcp_server/`:

| النوع | الأمر | يحتاج |
|---|---|---|
| unit | `.\.venv\Scripts\python.exe -m pytest -m "not integration"` | لا شيء: Product API وهمي (`httpx.MockTransport`) وSQLite في الذاكرة، والأدوات تُستدعى عبر `mcp.Client` حقيقي داخل العملية |
| integration | `.\.venv\Scripts\python.exe -m pytest -m integration` | `docker compose up -d`. يتخطى نفسه تلقائياً إذا كان الـMCP غير متاح |
| الكل | `.\.venv\Scripts\python.exe -m pytest` | |
