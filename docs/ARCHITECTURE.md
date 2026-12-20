# HBntory: المعمارية (Architecture)

> Task 0: Architecture and Planning. تصف هذه الوثيقة النظام المستهدف، ولا تحتوي على أي كود تنفيذي.
> وثائق مرتبطة: [CLIENT_WEB.md](CLIENT_WEB.md)، [AI_SERVICE.md](AI_SERVICE.md)، [MCP.md](MCP.md)، [architecture-diagram.md](architecture-diagram.md)، [DECISIONS.md](DECISIONS.md)، [MVP.md](MVP.md).

## 1. نظرة عامة

HBntory نظام لإدارة المخزون لشركة تجزئة لها عدة فروع. فيه نوعان من المستخدمين:

- **الموظفون (بتسجيل دخول):** يستخدمون الـ**Backoffice** لإدارة المستخدمين (الـadmin) أو لإدارة مخزون فرعهم فقط (المستخدم العادي).
- **العملاء (بدون تسجيل دخول):** يستخدمون الـ**Client Web Interface** لطرح أسئلة بلغة طبيعية (مثل: "أي فرع فيه المنتج X؟")، وتجيب عنها خدمة الـ**AI Query Service**.

معلومات المنتج (الاسم، الوصف، السعر، الصور، الفئة، المورّد) ملك لـ**Product API خارجي للقراءة فقط**. أما HBntory فيخزّن فقط: **من** (users)، و**أين** (branches)، و**كم** (كمية المخزون لكل فرع و`sku`).

يعمل النظام كست حاويات (containers) داخل ملف `docker-compose.yml` واحد، موزعة على ثلاث شبكات منفصلة (Docker networks)، بحيث لا يوجد مسار شبكي بين خدمة الذكاء الاصطناعي وقاعدة البيانات (القسم 3.1، وADR-017).

## 2. الخدمات ومسؤولية كل خدمة

| # | الخدمة (اسمها في compose) | المجلد | المسؤولية | التقنيات | المنفذ الداخلي | منفذ الـhost |
|---|---|---|---|---|---|---|
| 1 | `backoffice` | `backoffice/` | تطبيق ويب للموظفين: تسجيل الدخول، إدارة المستخدمين (admin)، عمليات مخزون الفرع. يملك الـDB schema والـmigrations، ويفرض كل صلاحيات الموظفين. | Python, Flask, Jinja2 (SSR), Flask-Login, Flask-WTF, SQLAlchemy, Alembic (Flask-Migrate) | 8000 | 8000 |
| 2 | `db` | لا يوجد (image) | تخزين علائقي لجداول `branches` و`users` و`stock`. | PostgreSQL 16 | 5432 | غير منشور افتراضياً. يُنشر عند الحاجة فقط بملف (`docker-compose.dbport.yml`) |
| 3 | `external-products-api` | لا يوجد (image جاهزة) | المصدر الوحيد لبيانات المنتجات، للقراءة فقط. | جاهز | 5000 | 5001 |
| 4 | `product_mcp_server` (alias `product-mcp-server`) | `product_mcp_server/` | MCP server يوفّر أدوات (tools) **للقراءة فقط**: أدوات منتجات عبر الـProduct API، وأدوات مخزون عبر الـDB بـrole للقراءة فقط. هو البوابة الوحيدة للبيانات بالنسبة للـAI. | Python, MCP SDK الرسمي (FastMCP), httpx, SQLAlchemy Core | 8002 (`/mcp`) | 8002 (للتطوير والاختبار اليدوي) |
| 5 | `ai-service` | `ai_service/` | API عام للإجابة عن الأسئلة. يشغّل الـAI agent الذي يستدعي أدوات الـMCP ويكتب إجابة مبنية على نتائجها فقط. stateless: سؤال واحد، إجابة واحدة. | Python, FastAPI, MCP client SDK, LLM SDK | 8001 | 8001 (للتطوير فقط) |
| 6 | `client_web` | `client_web/` | صفحة ويب بدون تسجيل دخول (محادثة بأسئلة مستقلة). ملفات static فقط، والصفحة تكلّم `ai_service` مباشرة بـCORS (ADR-016، و[CLIENT_WEB.md](CLIENT_WEB.md)). | Static HTML/CSS/JS على nginx:alpine | 80 | 8080 |

> كل منافذ الـhost في الجدول مربوطة على `127.0.0.1` فقط (مثل `"127.0.0.1:${BACKOFFICE_HOST_PORT:-8000}:8000"`): تفتح من الجهاز نفسه، ولا يصل إليها جهاز آخر على الشبكة. والخدمات تتواصل بينها بأسمائها داخل شبكتها فقط (القسم 3.1). ومنفذ قاعدة البيانات غير منشور، لأن أي منفذ منشور يمكن أن تصل إليه أي حاوية.

**ما ليس من مسؤولية أي خدمة:**

- الـBackoffice **لا** يستدعي الـAI service ولا الـMCP server.
- الـAI service **ليس لديه** أي DB credentials، و**لا** يستدعي الـProduct API مباشرة. يتواصل فقط مع الـMCP server (ومع مزوّد الـLLM).
- حساب الـadmin **لا** يدير المخزون، ويُفرض ذلك في الـbackend (انظر القسم 5).

## 3. التواصل بين الخدمات (البروتوكول والمنافذ)

| من | إلى | البروتوكول | العنوان (داخل compose) | الغرض |
|---|---|---|---|---|
| متصفح الموظف | `backoffice` | HTTP, HTML forms, session cookie | `http://localhost:8000` | كل صفحات الـBackoffice |
| `backoffice` | `db` | PostgreSQL wire protocol (SQLAlchemy + psycopg) | `postgresql://hbntory_app@db:5432/hbntory` | قراءة وكتابة users وbranches وstock |
| `backoffice` | `external-products-api` | HTTP REST, JSON | `http://external-products-api:5000/api/v1/...` | التحقق من الـSKU وعرض أسماء المنتجات بجانب المخزون |
| متصفح العميل | `client-web` | HTTP | `http://localhost:8080` | تحميل الصفحة |
| متصفح العميل (صفحة `client_web`) | `ai_service` | HTTP REST, JSON + CORS (origin `http://localhost:8080` فقط) | `http://localhost:8001/api/ask` | إرسال السؤال (ADR-016) |
| `ai-service` | مزوّد الـLLM | HTTPS | الإنترنت | تشغيل النموذج (الاتصال الوحيد الخارج إلى الإنترنت) |
| `ai-service` | `product-mcp-server` | MCP (JSON-RPC 2.0) عبر **Streamable HTTP** | `http://product-mcp-server:8002/mcp` | اكتشاف الأدوات واستدعاؤها |
| `product-mcp-server` | `external-products-api` | HTTP REST, JSON | `http://external-products-api:5000/api/v1/...` | أدوات المنتجات |
| `product-mcp-server` | `db` | PostgreSQL wire protocol بـ**role للقراءة فقط** | `postgresql://hbntory_readonly@db:5432/hbntory` | أدوات المخزون |

كل خدمة تقرأ هذه العناوين من environment variables، فيعمل نفس الكود على الـhost بعنوان `localhost:5001` وداخل compose بعنوان `external-products-api:5000`.

### 3.1 شبكات Docker: فصل الذكاء الاصطناعي عن قاعدة البيانات (ADR-017)

| الشبكة | الخدمات | الغرض |
|---|---|---|
| شبكة الخلفية (`backend_net`) | `db`، و`backoffice`، و`external-products-api`، و`product_mcp_server` | كل ما يقرأ أو يكتب البيانات |
| شبكة الذكاء الاصطناعي (`ai_net`) | `ai_service`، و`product_mcp_server` | المساعد الذكي وخادم الأدوات فقط |
| شبكة الصفحة (`web_net`) | `client_web` وحده | ملفات ثابتة. المتصفح يكلّم `ai_service` مباشرة |

- **الجسر الوحيد:** خادم الأدوات (`product_mcp_server`) هو الخدمة الوحيدة الموجودة في الشبكتين. فالذكاء الاصطناعي يصل للبيانات عبر أدواته الثماني فقط.
- **ما يقدر يوصله `ai_service`:**
  - اسم قاعدة البيانات (`db`) لا يُحل من داخله.
  - الاتصال بعنوانها المباشر على المنفذ (5432) ينقطع بعد انتهاء المهلة، لأن Docker يمنع المرور بين الشبكتين.
  - ونفس الشيء للوحة الموظفين.
- **ما زال يصل إليه:**
  - الإنترنت، مثل خدمة النموذج السحابي (Groq): الشبكة ليست داخلية (internal)، فالخروج للإنترنت مسموح.
  - الجهاز، أي النموذج المحلي (Ollama) عبر (`host.docker.internal`).
- **لماذا منفذ قاعدة البيانات غير منشور:** Docker يقبل الاتصال بأي منفذ منشور على الجهاز من أي شبكة، حتى لو كان مربوطاً على (`127.0.0.1`). جُرّب هذا فعلاً: مع نشر المنفذ (5432)، اتصلت خدمة الذكاء الاصطناعي بقاعدة البيانات بعنوانها المباشر. لذلك لا يُنشر إلا عند الحاجة، بملف (`docker-compose.dbport.yml`)، للتطوير والاختبارات.
- **الاختبار:** ملف اختبار العزل (`ai_service/tests/test_network_isolation.py`) يشغّل الفحوص من داخل حاوية `ai_service`.

## 4. البيانات المحلية مقابل بيانات الـProduct API

| البيانات | المالك | تُخزَّن في DB الخاصة بنا؟ | طريقة الحصول عليها |
|---|---|---|---|
| الفروع (id, name, location) | HBntory | نعم، `branches` | DB |
| المستخدمون (username, password hash, role, branch, علامة الـsoft-delete) | HBntory | نعم، `users` | DB |
| كمية المخزون لكل (فرع، SKU) | HBntory | نعم، `stock` | DB |
| اسم المنتج ووصفه وسعره وصوره وفئته ومورّده وأي metadata | Product API | **أبداً** | تُجلب مباشرة بالـSKU عند الحاجة |
| الفئات والمورّدون | Product API | **أبداً** | تُجلب مباشرة |

القواعد:

1. **الـSKU هو الرابط الوحيد.** `stock.product_sku` نص عادي مثل `HB-LAP-1001`. لا يمكن أن يكون foreign key لأن المنتج موجود في نظام آخر.
2. **الدمج وقت القراءة.** عندما تحتاج صفحة أو إجابة إلى اسم منتج، يجلبه الطرف المستدعي من الـProduct API (في الـBackoffice) أو عبر أدوات المنتجات في الـMCP (في الـAI)، ثم يدمجه مع صفوف المخزون في الذاكرة.
3. **لا حفظ لبيانات المنتجات.** لا يُكتب أي شيء من الـProduct API في الـDB أو في ملفات أو في الـlogs غير الـSKU. يوجد in-memory TTL cache اختياري ومؤجَّل في [MVP.md](MVP.md)، وإذا أُضيف فهو في ذاكرة العملية فقط ولا يُكتب على القرص.
4. **التحقق من الـSKU عند الإضافة (ADR-013).** كل عملية **إضافة** مخزون، حتى لو كان الصف موجوداً، تتأكد عبر `GET /api/v1/products/{sku}` أن المنتج موجود وأنه ليس discontinued. إذا كان الـProduct API متوقفاً تُرفض الإضافة (fail closed). أما **السحب** فلا يستدعي الـAPI أبداً، فيعمل للمنتجات الـdiscontinued وأثناء توقف الـAPI. التفاصيل في [DATABASE.md](DATABASE.md).

### الـschema المبدئي (تفاصيله في رسم الـER)

- `branches(id PK, name UNIQUE NOT NULL, location, created_at)`
- `users(id PK, username UNIQUE NOT NULL, password_hash NOT NULL, role NOT NULL CHECK IN ('admin','user'), branch_id FK NULL, deleted_at NULL, created_at, updated_at)`
  - `CHECK ((role = 'admin' AND branch_id IS NULL) OR (role = 'user' AND branch_id IS NOT NULL))`
  - admin واحد فقط: partial unique index على `role` حيث `role = 'admin'`.
- `stock(id PK, branch_id FK NOT NULL, product_sku NOT NULL, quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0), updated_at)`
  - `UNIQUE (branch_id, product_sku)`

## 5. الأمان والصلاحيات (تُفرض في الـbackend)

**الـBackoffice**

- تسجيل دخول بالـsession عبر Flask-Login. كلمات المرور تُعمل لها hash بـ`generate_password_hash` من Werkzeug (scrypt)، وتُتحقق بـ`check_password_hash`. لا تُخزَّن كلمة مرور بشكل نصي ولا تُكتب في الـlogs.
- كل form يغيّر بيانات فيه CSRF token (Flask-WTF).
- حماية المسارات (route guards):
  - `@login_required` على كل الصفحات ما عدا `/login`.
  - `@admin_required` على `/admin/*` (إدارة المستخدمين).
  - `@user_required` على `/stock/*`. الـadmin يحصل هنا على **403** لأنه لا يدير المخزون.
- **حصر البيانات في الفرع (branch scoping):** الـ`branch_id` للمستخدم العادي يؤخذ دائماً من سجل المستخدم المسجّل دخوله والذي يُحمَّل في كل request، و**لا** يؤخذ أبداً من الـURL أو من حقل في الـform أو من query parameter. كل استعلام مخزون مفلتر بـ`current_user.branch_id`.
- **الـsoft-delete:** تعبئة `deleted_at` تمنع تسجيل الدخول، والـsession loader لا يرجع أي مستخدم لحساب محذوف، فتنتهي أي session مفتوحة عند الـrequest التالي. لا يُحذف المخزون عند حذف مستخدم.
- تغيير فرع المستخدم يسري من الـrequest التالي، لأن المستخدم يُعاد تحميله من الـDB في كل مرة.
- لا SSL، كما تسمح المتطلبات. الـsession cookies بخاصيتي `HttpOnly` و`SameSite=Lax`.

**مسار الـAI (عام)**

- الـClient والـAI service بدون تسجيل دخول، و**للقراءة فقط بحكم التصميم**: الـMCP server لا يوفّر إلا أدوات قراءة، والـDB role الخاص به لديه صلاحية `SELECT` فقط على `branches` و`stock`، ولا يصل إلى `users` إطلاقاً.
- الـAI service يتحقق من المدخلات: السؤال مطلوب وحدّه 500 حرف. ويفرض حداً لعدد استدعاءات الأدوات في كل request، ومهلة زمنية كلية (timeout).

## 6. سلامة بيانات المخزون

- `quantity >= 0` مضمونة بـ`CHECK` constraint في الـDB، وليس بكود التطبيق فقط.
- المدخلات تُتحقق في طبقة الـform على أنها أعداد صحيحة موجبة (`> 0`).
- **السحب (withdraw)** عملية update ذرّية مشروطة واحدة: تُنقص الكمية فقط إذا كانت كافية، ثم يُفحص عدد الصفوف المتأثرة. صفر صفوف يعني "المخزون غير كافٍ"، ويظهر للمستخدم كخطأ في الـform. هذا يمنع التعارض (race) بين موظفَين من نفس الفرع.
- **الإضافة (add)** عملية upsert ذرّية على `(branch_id, product_sku)`.

## 7. التعامل مع أعطال الـProduct API

كل الاستدعاءات للـProduct API، من الـBackoffice ومن الـMCP server، تمر عبر client module صغير في كل خدمة وبنفس السلوك:

| الحالة | كيف تُكتشف | السلوك |
|---|---|---|
| قائمة فاضية | `200` مع قائمة فاضية | نتيجة صحيحة: "لا توجد منتجات"، وليست خطأ. |
| منتج غير موجود | `404` | تتحول إلى `PRODUCT_NOT_FOUND`. الـBackoffice يعرض "SKU غير معروف" ويرفض إنشاء صف المخزون. الـMCP يرجع نتيجة "غير موجود" بشكل منظم. |
| بطء (`simulate_delay_ms`) | timeout: ثانيتان للاتصال، 5 ثوانٍ للقراءة | تتحول إلى `PRODUCT_API_UNAVAILABLE` بعد إعادة محاولة واحدة لطلبات الـGET. |
| توقف الخدمة (`force_error=true`، 5xx، رفض الاتصال) | exception أو status code | تتحول إلى `PRODUCT_API_UNAVAILABLE`. |

السلوك عند التعطل الجزئي:

- **قائمة المخزون في الـBackoffice:** إذا كان الـProduct API متوقفاً تبقى الصفحة تعرض الـSKU والكمية، مع رسالة أعلى الصفحة "تفاصيل المنتجات غير متوفرة مؤقتاً". وعمليات المخزون على الصفوف الموجودة تستمر.
- **أدوات الـMCP** لا ترمي exceptions خام إلى الـagent أبداً. ترجع نتائج منظمة مثل `{"ok": false, "error": {"code": "PRODUCT_API_UNAVAILABLE", "message": "..."}}`، حتى يقول الـagent إن المعلومة غير متوفرة بدل أن يخمّن.
- يُستخدم `GET /health` الخاص بالـProduct API في health check الخاص بالـMCP server، وفي `healthcheck`/`depends_on` داخل compose.

## 8. كيف يصل الـAI agent إلى المنتجات والمخزون

الـAI service يشغّل **agent واحداً** (LLM مع tool use). عند التشغيل يتصل بالـMCP server عبر Streamable HTTP ويجلب قائمة الأدوات المتاحة. ولا يصل إلى البيانات **إلا** عبر هذه الأدوات:

**أدوات المنتجات** (مصدرها الـProduct API):

| الأداة | المدخلات | المخرجات |
|---|---|---|
| `list_products` | اختياري: `category`، `limit` | قائمة `{sku, name, category, price}` |
| `search_products` | `query` | المنتجات المطابقة، وتُستخدم لتحويل اسم المنتج إلى SKU |
| `get_product` | `sku` | بيانات المنتج كاملة، أو `product_not_found` |

**أدوات المخزون** (قراءة فقط من الـDB، توسعة لـMCP server الخاص بنا):

| الأداة | المدخلات | المخرجات |
|---|---|---|
| `list_branches` | لا شيء | `[{branch_id, name, location}]` |
| `find_branches_with_product` | `sku` | الفروع التي فيها كمية > 0 من هذا الـSKU |
| `get_stock_by_branch` | `branch` (id أو اسم) | `[{sku, quantity}]` لهذا الفرع (الكمية > 0) |
| `find_branches_for_order` | `items: [{sku, quantity}]` | الفروع التي تغطي الطلب **كاملاً**. وإذا لم يوجد فرع كهذا، أقرب الفروع مع الكميات الناقصة. الحساب يتم في الكود بشكل حتمي (deterministic). |

**قواعد منع اختراع المعلومات (grounding)**، في الـsystem prompt ومفروضة بالتصميم:

1. كل معلومة في الإجابة يجب أن تأتي من نتيجة أداة في نفس الـrequest. ممنوع على النموذج استخدام معرفته الخاصة عن المنتجات أو الأسعار أو المخزون.
2. إذا رجعت أداة بـ"غير موجود" أو نتيجة فاضية أو "غير متوفر"، تقول الإجابة ذلك صراحة ("هذه المعلومة غير متوفرة حالياً").
3. أسماء المنتجات التي يكتبها العميل تُحوَّل إلى SKU عبر `search_products`. إذا طابق أكثر من منتج، يعرض الـagent الخيارات بدل أن يختار واحداً بالتخمين.
4. الحسابات والمطابقة على المخزون (سؤال الطلب المتعدد) تتم في `find_branches_for_order`، وليس في الـLLM.
5. temperature منخفضة، وحد أقصى لعدد استدعاءات الأدوات لكل سؤال (مثلاً 8)، ومهلة كلية (مثلاً 30 ثانية). إذا انتهى الحد، يجيب الـagent بما تحقق منه ويقول إن الباقي غير متوفر.
6. كل سؤال مستقل: لا توجد ذاكرة محادثة بين الـrequests.

## 9. تدفق سؤال من العميل خطوة بخطوة

السؤال المثال: *"أبغى 3 من HB-LAP-1001، و2 من 'wireless mouse'، و4 من HB-KBD-2002. أي فرع أزور؟"*

1. **الـClient:** يكتب العميل السؤال في صفحة `client_web` ويضغط "اسأل". ترسل الصفحة `POST http://localhost:8001/api/ask` بالجسم `{"question": "..."}` (العنوان من `config.js`).
2. **CORS:** المتصفح يتأكد أن `ai_service` يسمح للـorigin `http://localhost:8080` (الوحيد المسموح)، ثم يرسل الطلب. nginx يقدّم الصفحة فقط ولا يمرّر الطلبات (ADR-016).
3. **الـAI service، التحقق:** يتأكد أن السؤال غير فارغ وطوله 500 حرف أو أقل، ثم يبدأ الـtimeout الخاص بالطلب.
4. **الـAI service، بدء الـagent:** يبني الـprompt (system prompt فيه قواعد الـgrounding، وقائمة الأدوات من الـMCP، وسؤال العميل) ويستدعي الـLLM.
5. **تحديد المنتجات:** يطلب الـLLM استدعاء `search_products("wireless mouse")`. يمرّر الـAI service الاستدعاء عبر الـMCP إلى `product-mcp-server`، الذي يستدعي `GET /api/v1/products/search?q=wireless%20mouse` من الـProduct API ويرجع مثلاً تطابقاً واحداً `HB-MOU-3003`. لو وُجد أكثر من تطابق، يتوقف الـagent ويطلب من العميل أن يختار. ولو لم يوجد أي تطابق، يقول إن هذا المنتج غير موجود.
6. **فحص المخزون:** يطلب الـLLM استدعاء `find_branches_for_order([{HB-LAP-1001, 3}, {HB-MOU-3003, 2}, {HB-KBD-2002, 4}])`. ينفّذ الـMCP server استعلام SQL للقراءة فقط على `stock` مع `branches`، ويحسب في الكود أي الفروع تغطي كل الكميات.
7. **نتيجة الأداة:** مثلاً `{"full_matches": [{"branch": "Riyadh Center", ...}], "partial_matches": [...]}`.
8. **إثراء اختياري:** قد يستدعي الـLLM `get_product` لكل SKU لعرض أسماء المنتجات في الإجابة.
9. **الإجابة:** يكتب الـLLM الإجابة النهائية من نتائج الأدوات فقط، مثل: "زر فرع Riyadh Center، فيه المنتجات الثلاثة بالكميات التي تحتاجها". ولو لم يكن هناك فرع فيه كل شيء، يقول ذلك ويعرض أقرب الخيارات مع ما ينقص كلاً منها.
10. **الرد:** يرجع الـAI service الجسم `{"answer": "...", "sources": [الأدوات المستدعاة], "status": "ok" | "partial" | "unavailable"}`.
11. **الـClient:** تعرض الصفحة الإجابة. السؤال التالي يبدأ من الخطوة 1 بدون أي ذاكرة عن هذا السؤال.

**مسار الفشل:** إذا كان الـProduct API متوقفاً في الخطوة 5، ترجع أداة الـMCP `PRODUCT_API_UNAVAILABLE`، وتقول الإجابة إن معلومات المنتجات غير متوفرة حالياً. وإذا تعذّر الوصول إلى الـMCP server أو إلى الـLLM، يرجع الـAI service حالة HTTP 503 مع رسالة ثابتة غير مولَّدة.

### أمثلة أسئلة أخرى والأدوات التي تستخدمها

| السؤال | الأدوات |
|---|---|
| أي فرع فيه المنتج X؟ | `search_products` (إذا أُعطي اسم) ← `find_branches_with_product` |
| ما منتجات الفرع Y؟ | `list_branches` (لتحديد الفرع بالاسم) ← `get_stock_by_branch` ← `list_products` أو `get_product` للأسماء |
| تفاصيل المنتج XX | `get_product` (أو `search_products` أولاً) |
| 3 من X و2 من Y و4 من Z، أي فرع أزور؟ | `search_products` عند الحاجة ← `find_branches_for_order` |

## 10. الإعدادات (environment variables)

| المتغير | تستخدمه | مثال |
|---|---|---|
| `DATABASE_URL` | backoffice | `postgresql+psycopg://hbntory_app:***@db:5432/hbntory` |
| `READONLY_DATABASE_URL` | product-mcp-server | `postgresql+psycopg://hbntory_readonly:***@db:5432/hbntory` |
| `PRODUCT_API_URL` | backoffice, product-mcp-server | `http://external-products-api:5000` (على الـhost: `http://localhost:5001`) |
| `PRODUCT_API_READ_TIMEOUT_S` | backoffice, product-mcp-server | `5` |
| `SECRET_KEY` | backoffice | قيمة عشوائية، لا تُرفع إلى git |
| `MCP_SERVER_URL` | ai-service | `http://product-mcp-server:8002/mcp` |
| `LLM_API_KEY`، `LLM_MODEL` | ai-service | مفتاح المزوّد (لا يُرفع إلى git)، ومعرّف النموذج |
| `AGENT_MAX_TOOL_CALLS`، `AGENT_TIMEOUT_S` | ai-service | `8`، `30` |

الأسرار في ملف `.env` مضاف إلى `.gitignore`. وملف `.env.example` المرفوع في الـrepo يحتوي أسماء المتغيرات بقيم وهمية.
