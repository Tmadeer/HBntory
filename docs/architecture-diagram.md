# HBntory: الرسوم المعمارية

> النصوص داخل الرسوم بالإنجليزية عن قصد، لأن Mermaid لا يعرض النص العربي (RTL) بشكل سليم داخل العُقد في كثير من الأدوات. الشرح حول الرسوم بالعربية.
> التفاصيل الكاملة في [ARCHITECTURE.md](ARCHITECTURE.md).

## 1. الخدمات والاتصالات

الأسهم تبيّن اتجاه الطلب، وعليها البروتوكول والمنفذ. الخطوط المتقطعة اتصالات للقراءة فقط.

- **الشبكات (ADR-017):** خدمة الذكاء الاصطناعي في شبكتها (`ai_net`)، وقاعدة البيانات ولوحة الموظفين وواجهة المنتجات في شبكة الخلفية (`backend_net`). وخادم الأدوات (`product_mcp_server`) هو الجسر الوحيد بينهما، فلا يوجد أي مسار شبكي من الذكاء الاصطناعي إلى قاعدة البيانات.
- صفحة العميل تُحمَّل من `client_web`، ثم المتصفح يكلّم `ai_service` **مباشرة** على المنفذ 8001 (CORS يسمح لـ`http://localhost:8080` فقط)، حسب [ADR-016](DECISIONS.md#adr-016-الصفحة-تكلّم-الـai-service-مباشرة-cors-بدل-reverse-proxy) الذي حلّ محل الـreverse proxy في ADR-011.
- الـLLM افتراضياً Ollama على جهازك (خارج Docker، يوصله `ai_service` عبر `host.docker.internal:11434`)، أو Claude عبر الإنترنت إذا `LLM_PROVIDER=anthropic` ([ADR-015](DECISIONS.md#adr-015-نموذج-ذكاء-اصطناعي-محلي-ollama-افتراضياً-ومزوّد-قابل-للتبديل)).

```mermaid
flowchart LR
    staff(["Staff browser"])
    customer(["Customer browser"])
    llm[("LLM<br/>Ollama on host :11434 (default)<br/>or Anthropic API")]

    subgraph web_net["web_net"]
        clientweb["client_web<br/>nginx static files<br/>:80 (host 8080)"]
    end
    subgraph ai_net["ai_net"]
        ai["ai_service<br/>FastAPI + AI agent<br/>:8001"]
    end
    mcp["product_mcp_server<br/>MCP, Streamable HTTP<br/>:8002 /mcp<br/>(ai_net + backend_net: the only bridge)"]
    subgraph backend_net["backend_net"]
        backoffice["backoffice<br/>Flask + Jinja2 SSR, gunicorn<br/>:8000"]
        db[("db<br/>PostgreSQL 16<br/>:5432 (not published)")]
        papi["external-products-api<br/>read-only<br/>:5000 (host 5001)"]
    end

    staff -- "HTTP, HTML forms<br/>session cookie + CSRF" --> backoffice
    backoffice -- "SQL read/write<br/>role hbntory_app" --> db
    backoffice -- "HTTP REST JSON<br/>validate SKU, names" --> papi

    customer -- "HTTP GET page" --> clientweb
    customer -- "REST POST /api/ask<br/>CORS: only :8080" --> ai
    ai -- "HTTP chat + tools" --> llm
    ai -- "MCP JSON-RPC<br/>Streamable HTTP" --> mcp
    mcp -. "HTTP REST JSON" .-> papi
    mcp -. "SQL SELECT only<br/>role hbntory_readonly" .-> db
```

## 2. رسم ER المبدئي (users, branches, stock)

- الـ`product_sku` في جدول `stock` نص يشير إلى منتج في الـProduct API، ولهذا لا يوجد له foreign key.
- لا توجد أي أعمدة لبيانات المنتج (الاسم، الوصف، السعر، الصور).
- `users.branch_id` قيمته `NULL` للـadmin فقط.

```mermaid
erDiagram
    BRANCHES ||--o{ USERS : "employs"
    BRANCHES ||--o{ STOCK : "holds"

    BRANCHES {
        int id PK
        string name UK "NOT NULL"
        string location
        datetime created_at
    }

    USERS {
        int id PK
        string username UK "NOT NULL"
        string password_hash "scrypt via Werkzeug"
        string role "admin or user, single admin"
        int branch_id FK "NULL only for admin"
        datetime deleted_at "NULL means active (soft-delete)"
        datetime created_at
        datetime updated_at
    }

    STOCK {
        int id PK
        int branch_id FK "NOT NULL"
        string product_sku "external product id, e.g. HB-LAP-1001"
        int quantity "NOT NULL, CHECK quantity >= 0"
        datetime updated_at
    }
```

**القيود (constraints) التي لا يظهرها الرسم:**

| الجدول | القيد |
|---|---|
| `users` | `CHECK (role IN ('admin','user'))` |
| `users` | `CHECK ((role='admin' AND branch_id IS NULL) OR (role='user' AND branch_id IS NOT NULL))` |
| `users` | partial unique index على `role` حيث `role='admin'`، لضمان admin واحد فقط |
| `stock` | `UNIQUE (branch_id, product_sku)` |
| `stock` | `CHECK (quantity >= 0)` |

## 3. تدفق سؤال العميل (sequence)

السؤال المثال: طلب متعدد المنتجات، "أي فرع أزور؟".

```mermaid
sequenceDiagram
    autonumber
    actor C as Customer
    participant W as client-web (nginx)
    participant A as ai-service (agent)
    participant L as LLM provider
    participant M as product-mcp-server
    participant P as external-products-api
    participant D as db (read-only)

    C->>W: Type question, click Ask
    W->>A: POST /api/ask {question}
    A->>A: Validate input, start timeout
    A->>L: System prompt + tools + question
    L-->>A: Tool call search_products("wireless mouse")
    A->>M: MCP tools/call search_products
    M->>P: GET /api/v1/products/search?q=wireless mouse
    P-->>M: 200 [HB-MOU-3003]
    M-->>A: {ok: true, products: [...]}
    A->>L: Tool result
    L-->>A: Tool call find_branches_for_order(items)
    A->>M: MCP tools/call find_branches_for_order
    M->>D: SELECT stock JOIN branches WHERE sku IN (...)
    D-->>M: Rows
    M->>M: Compute full and partial matches in code
    M-->>A: {full_matches, partial_matches}
    A->>L: Tool result
    L-->>A: Final answer (grounded in tool results)
    A-->>W: 200 {answer, sources, status}
    W-->>C: Show answer

    Note over M,P: If the Product API is slow or down,<br/>the tool returns PRODUCT_API_UNAVAILABLE<br/>and the answer says the info is unavailable.
```

## 4. صلاحيات الـBackoffice

```mermaid
flowchart TD
    req["Incoming request"] --> logged{"Logged in and<br/>not soft-deleted?"}
    logged -- "no" --> login["Redirect to /login"]
    logged -- "yes" --> route{"Route prefix"}
    route -- "/admin/*" --> isadmin{"role == admin?"}
    isadmin -- "yes" --> adminok["User management<br/>list, create, edit, soft-delete,<br/>change password, change branch"]
    isadmin -- "no" --> f1["403 Forbidden"]
    route -- "/stock/*" --> isuser{"role == user?"}
    isuser -- "yes" --> scoped["Stock operations<br/>filtered by current_user.branch_id"]
    isuser -- "no (admin)" --> f2["403 Forbidden"]
```
