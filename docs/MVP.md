# HBntory: خطة الـMVP

> مبنية على [ARCHITECTURE.md](ARCHITECTURE.md) و[DECISIONS.md](DECISIONS.md).

## 1. هدف الـMVP

نسخة تعمل كاملة من البداية إلى النهاية بأمر `docker compose up`:

1. الـadmin يسجّل دخوله ويدير المستخدمين.
2. موظف الفرع يسجّل دخوله ويضيف ويسحب ويستعلم عن مخزون فرعه فقط.
3. العميل يسأل من صفحة الويب، ويحصل على إجابة مبنية على بيانات حقيقية من الـProduct API والـDB، أو على "المعلومة غير متوفرة".
4. النظام يتعامل بشكل صحيح مع: قائمة فاضية، 404، بطء الـProduct API، وتوقفه.

## 2. ترتيب التنفيذ

القاعدة: **نتفق على العقود (contracts) أولاً**، ثم نعمل بالتوازي. المراحل 2-3 و4 و5-6 يمكن أن تعمل معاً بعد المرحلة 1، كلٌّ عند شخص.

### المرحلة 0: الهيكل والعقود (الكل معاً)

- إنشاء الـrepo بهيكل المجلدات (القسم 5)، و`.gitignore`، و`.env.example`.
- `docker-compose.yml` مبدئي فيه `db` و`external-products-api` فقط، والتأكد من `GET /health`.
- كتابة العقود في `docs/`:
  - أسماء أدوات الـMCP ومدخلاتها ومخرجاتها وأكواد الأخطاء (`PRODUCT_NOT_FOUND`، `PRODUCT_API_UNAVAILABLE`، `BRANCH_NOT_FOUND`).
  - شكل `POST /api/ask` (الطلب، الرد، أكواد الحالة).
  - الـDB schema النهائي للـMVP.
- **معيار الانتهاء:** `docker compose up` يشغّل الـDB والـProduct API، والعقود مكتوبة ومتفق عليها.

### المرحلة 1: قاعدة البيانات (الشخص A)

- SQLAlchemy models لـ`branches` و`users` و`stock` مع كل القيود.
- أول Alembic migration.
- أمر CLI `flask create-admin` وأمر `flask seed` (فروع تجريبية، ومستخدمين، ومخزون بـSKUs حقيقية من الـProduct API).
- إنشاء الـrole `hbntory_readonly` بصلاحية `SELECT` على `branches` و`stock` فقط (سكربت init للـDB).
- **معيار الانتهاء:** الـmigration تعمل على PostgreSQL، وtests تثبت أن الكمية السالبة تُرفض وأن الـadmin الثاني يُرفض.

### المرحلة 2: الـBackoffice، المصادقة وإدارة المستخدمين (الشخص A)

- تسجيل الدخول والخروج (Flask-Login، Werkzeug scrypt، CSRF).
- الـdecorators: `@admin_required` و`@user_required`.
- صفحات الـadmin: عرض المستخدمين، إنشاء، تعديل، soft-delete، تغيير كلمة المرور، تغيير الفرع.
- **معيار الانتهاء:** tests للصلاحيات: مستخدم عادي يحصل على 403 في `/admin/*`، والـadmin يحصل على 403 في `/stock/*`، والمستخدم المحذوف لا يستطيع الدخول.

### المرحلة 3: الـBackoffice، المخزون (الشخص A، بمساعدة الشخص B في الـProduct API client)

- Product API client (timeout، إعادة محاولة، تحويل الأخطاء).
- صفحة مخزون الفرع: SKU، الكمية، واسم المنتج من الـAPI، مع رسالة عند تعطله.
- إضافة (مع التحقق من الـSKU عند الإنشاء)، وسحب (update ذرّي)، واستعلام عن SKU.
- **معيار الانتهاء:** tests للسحب أكثر من المتاح، ولـSKU غير موجود، وللـAPI المتوقف، ولمحاولة الوصول لمخزون فرع آخر.

### المرحلة 4: الـProduct MCP Server (الشخص B)

- Streamable HTTP على المنفذ 8002.
- أدوات المنتجات أولاً (المطلوبة): `list_products`، `get_product_details`، ثم `search_products`.
- أدوات المخزون: `list_branches`، `get_stock_for_product`، `list_branch_stock`، `find_branches_for_order`.
- نتائج منظمة للأخطاء، وعدم رمي exceptions للـclient.
- **معيار الانتهاء:** كل أداة تعمل من MCP Inspector، وunit tests لـ`find_branches_for_order` (مطابقة كاملة، جزئية، لا شيء)، وtests لحالات الـAPI الأربع.

### المرحلة 5: الـAI Query Service (الشخص C)

- FastAPI بمسار `POST /api/ask` و`GET /health`.
- MCP client يتصل بالخادم ويجلب الأدوات.
- حلقة الـagent مع system prompt فيه قواعد الـgrounding، وحد الاستدعاءات، والـtimeout.
- خلال التطوير قبل جاهزية المرحلة 4: يعمل على MCP server وهمي (mock) يطابق العقد.
- **معيار الانتهاء:** الأسئلة الأربعة في المتطلبات تُجاب بشكل صحيح، وسؤال عن منتج غير موجود يرجع "غير متوفر"، وتعطل الـProduct API يظهر في الإجابة بدل أن يُخترع شيء.

### المرحلة 6: الـClient Web Interface (الشخص C)

- صفحة واحدة: مربع سؤال، زر، مؤشر تحميل، منطقة إجابة، رسالة خطأ ودّية.
- إعداد nginx للملفات الثابتة والـreverse proxy.
- **معيار الانتهاء:** سؤال من المتصفح على `http://localhost:8080` يصل ويُجاب.

### المرحلة 7: التكامل والتجهيز للعرض (الكل)

- `docker-compose.yml` كامل بـ`healthcheck` و`depends_on`.
- اختبار end-to-end لسيناريو العرض (القسم 7).
- تحديث `README.md` بطريقة التشغيل، والحسابات التجريبية، والأسئلة المثال.
- **معيار الانتهاء:** شخص من خارج الفريق يشغّل المشروع من `README.md` فقط.

## 3. ما نؤجله (خارج الـMVP)

| الميزة | سبب التأجيل |
|---|---|
| in-memory TTL cache لبيانات المنتجات | تحسين أداء فقط، ويجب الانتباه أنه لا يُكتب على القرص (ADR-007) |
| جدول `stock_movements` (سجل حركات المخزون) | مفيد للتدقيق لكنه غير مطلوب |
| SSE لعرض الإجابة تدريجياً | REST يكفي للـMVP (ADR-002) |
| rate limiting على `/api/ask` | مهم قبل نشر عام، وليس للعرض |
| إدارة الفروع من الواجهة (إنشاء وتعديل) | الفروع تُضاف بأمر الـseed، والمتطلب لا يشترط ذلك |
| إعادة تعيين كلمة المرور بالبريد | لا يوجد بريد في المتطلبات، والـadmin يغيّرها |
| SSL/HTTPS | غير مطلوب حسب المتطلبات |
| Argon2id | مسار ترقية لاحق (ADR-006) |

## 4. ميزات اختيارية إذا توفر وقت

بالترتيب حسب الفائدة مقابل الجهد:

1. **إظهار المصادر في الإجابة:** عرض الأدوات المستخدمة أو الـSKUs تحت الإجابة، فيزيد ثقة العميل. جهد قليل لأن `sources` موجودة في الرد.
2. **أداة `get_products_by_skus`:** جلب عدة منتجات في استدعاء واحد لسؤال "منتجات الفرع Y"، فتقل الاستدعاءات.
3. **تنبيه المخزون المنخفض في الـBackoffice:** تلوين المنتجات التي كميتها أقل من حد معيّن.
4. **بحث وتصفية في صفحة مخزون الفرع** حسب الفئة (من الـProduct API).
5. **اقتراح الجمع بين فرعين** عندما لا يغطي فرع واحد الطلب.
6. **SSE streaming** للإجابة.
7. **agent للتحقق** يراجع الإجابة مقابل نتائج الأدوات قبل إرسالها.
8. **سجل حركات المخزون** مع صفحة تعرضه.

## 5. هيكل المجلدات

```text
hbntory/
├── docker-compose.yml
├── .env.example
├── .gitignore
├── README.md
├── docs/
│   ├── ARCHITECTURE.md
│   ├── architecture-diagram.md
│   ├── DECISIONS.md
│   └── MVP.md
├── backoffice/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app/
│   │   ├── __init__.py          # create_app factory
│   │   ├── config.py
│   │   ├── extensions.py        # db, login_manager, csrf, migrate
│   │   ├── models.py            # Branch, User, Stock
│   │   ├── auth/                # login, logout, decorators
│   │   ├── admin/               # user management views + forms
│   │   ├── stock/               # branch stock views + forms
│   │   ├── services/
│   │   │   └── products_client.py
│   │   ├── cli.py               # create-admin, seed
│   │   └── templates/
│   ├── migrations/
│   └── tests/
├── product_mcp_server/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── server.py                # MCP app, Streamable HTTP
│   ├── tools/
│   │   ├── products.py
│   │   └── stock.py
│   ├── clients/
│   │   └── products_api.py
│   ├── db.py                    # read-only engine, table definitions
│   └── tests/
├── ai_service/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py              # FastAPI, /api/ask, /health
│   │   ├── agent.py             # tool-use loop
│   │   ├── mcp_client.py
│   │   ├── prompts.py           # system prompt + grounding rules
│   │   └── schemas.py
│   └── tests/
├── client_web/
│   ├── Dockerfile
│   ├── nginx.conf
│   └── static/
│       ├── index.html
│       ├── app.js
│       └── styles.css
└── db/
    └── init/
        └── 01-readonly-role.sql
```

> مجلد `db/init/` إضافة صغيرة على الهيكل المقترح، لسكربت إنشاء الـrole للقراءة فقط عند أول تشغيل للـDB.

## 6. تقسيم العمل على 3 أشخاص

| | الشخص A: Backoffice و DB | الشخص B: MCP و التكامل | الشخص C: AI و Client |
|---|---|---|---|
| المسؤولية الأساسية | `backoffice/`، الـmodels، الـmigrations، الـseed | `product_mcp_server/`، `docker-compose.yml`، `db/init/` | `ai_service/`، `client_web/` |
| المراحل | 1، 2، 3 | 4، وقيادة 7 | 5، 6 |
| يسلّم للآخرين | الـschema والـseed مبكراً (يحتاجهما B) | أدوات MCP تعمل (يحتاجها C)، وProduct API client يُعاد استخدامه في الـBackoffice | الـsystem prompt وأسئلة الاختبار |
| يعتمد على | لا شيء بعد المرحلة 0 | الـschema من A | عقد أدوات الـMCP من المرحلة 0، ثم الخادم الحقيقي من B |
| الاختبارات | الصلاحيات، والقيود، وعمليات المخزون | الأدوات، وحالات الـAPI الأربع، و`find_branches_for_order` | الأسئلة الأربعة، والـgrounding، والـtimeouts |

**مسؤوليات مشتركة:**

- المرحلتان 0 و7 للجميع.
- كل pull request يراجعه شخص آخر على الأقل.
- أي تغيير في عقد (أدوات الـMCP، أو `/api/ask`، أو الـschema) يُتفق عليه ويُحدَّث في `docs/` قبل الكود.
- الـProduct API client متشابه في خدمتين: يكتبه B ويراجعه A، وكل خدمة تحمل نسخة خاصة بها حتى تبقى الخدمات مستقلة.

**تقليل الانتظار بين الأشخاص:**

- C يبدأ على mock MCP server يطابق العقد، ولا ينتظر B.
- B يبدأ أدوات المنتجات (لا تحتاج DB) بينما ينهي A الـschema.
- A يستخدم الـProduct API مباشرة من المرحلة 0 لأنه جاهز في Docker.

## 7. سيناريو العرض (Definition of Done للـMVP)

1. `docker compose up`، وكل الخدمات بحالة healthy.
2. الـadmin يدخل، وينشئ مستخدماً لفرع، ويغيّر فرعه، ثم يحذفه soft-delete، ويحاول المستخدم الدخول فيُرفض.
3. موظف الفرع يدخل، ويضيف مخزوناً لـSKU صحيح، ويُرفض SKU غير موجود، ويُرفض سحب أكثر من المتاح، ولا يرى مخزون فرع آخر.
4. العميل يسأل الأسئلة الأربعة من المتطلبات ويحصل على إجابات صحيحة.
5. العميل يسأل عن منتج غير موجود، فيحصل على "غير متوفر".
6. تشغيل الـProduct API بـ`force_error=true` ثم بـ`simulate_delay_ms`: الـBackoffice يعرض المخزون مع رسالة، والـAI يقول إن معلومات المنتجات غير متوفرة، ولا يتعطل شيء.
