# HBntory

نظام إدارة مخزون لشركة تجزئة لها عدة فروع، مشروع Holberton.

## نظرة عامة على المشروع

HBntory يتكون من جزأين:

1. **Backoffice للموظفين** (يحتاج تسجيل دخول):
   - **الأدمن:** حساب واحد فقط، يدير المستخدمين فقط.
   - **موظف الفرع:** يدير مخزون فرعه فقط (إضافة، سحب، استعلام، عرض).
2. **صفحة للعملاء** بدون تسجيل دخول، يسألون فيها بالعربي أو بالإنجليزي عن المنتجات ومخزون الفروع. يجيبهم **AI agent** من بيانات المتجر فقط، ولا يخترع معلومات.

**مصادر البيانات:**
- **المنتجات** (الاسم، والسعر، والمواصفات، والمورد) تجي من **Product API** خارجي للقراءة فقط.
- **قاعدة البيانات** تحفظ فقط: الفروع، والمستخدمين، والمخزون (`branch_id`، `product_sku`، `quantity`).
- ما نخزن أي بيانات عن المنتج نفسه، والكمية ما تكون سالبة أبداً.

| الخدمة | المجلد | التقنية | الرابط من جهازك |
|---|---|---|---|
| Backoffice | [backoffice/](backoffice/) | Flask + Jinja2 SSR، gunicorn | **http://localhost:8000** |
| صفحة العميل | [client_web/](client_web/) | HTML/CSS/JS على nginx | **http://localhost:8080** |
| AI Query Service | [ai_service/](ai_service/) | FastAPI + agent مع tool use | http://localhost:8001 |
| Product MCP Server | [product_mcp_server/](product_mcp_server/) | MCP Python SDK، Streamable HTTP | http://localhost:8002/mcp |
| قاعدة البيانات | [db/](db/) | PostgreSQL 16 | غير منشورة افتراضياً ([التفاصيل](#قاعدة-البيانات-من-جهازك)) |
| Product API (جاهز، لا نعدّله) | [external/products-api/](external/products-api/) | Flask | http://localhost:5001 |

## أعضاء الفريق

- Tumadhir Hani AlFattah
- Shada Abdulaziz Haddad
- Sarah Ali Alshahrani

عرض المشروع (الشرائح، وسكربت العرض والديمو، والأسئلة المتوقعة، وسكربتات يوم العرض): [docs/presentation/](docs/presentation/README.md).

## ملخص المعمارية

كل الخدمات تشتغل في Docker بأمر واحد، ما عدا نموذج الذكاء الاصطناعي: هذا يشتغل على جهازك بـOllama، أو تستخدم Claude عبر الإنترنت. التفاصيل في [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)، والرسوم في [docs/architecture-diagram.md](docs/architecture-diagram.md).

```mermaid
flowchart LR
    staff(["Staff browser"])
    customer(["Customer browser"])
    llm[("LLM<br/>Ollama on host :11434 (default)<br/>or Anthropic API")]

    subgraph web_net["web_net"]
        clientweb["client_web<br/>nginx static<br/>host 8080"]
    end
    subgraph ai_net["ai_net"]
        ai["ai_service<br/>FastAPI + AI agent<br/>:8001"]
    end
    mcp["product_mcp_server<br/>MCP Streamable HTTP<br/>:8002 /mcp<br/>(the only bridge)"]
    subgraph backend_net["backend_net"]
        backoffice["backoffice<br/>Flask SSR + gunicorn<br/>:8000"]
        db[("db<br/>PostgreSQL 16<br/>:5432 (not published)")]
        papi["external-products-api<br/>read-only<br/>host 5001"]
    end

    staff -- "HTML forms, session + CSRF" --> backoffice
    backoffice -- "SQL read/write" --> db
    backoffice -- "REST JSON" --> papi
    customer -- "GET page" --> clientweb
    customer -- "REST POST /api/ask (CORS)" --> ai
    ai -- "chat + tools" --> llm
    ai -- "MCP tools" --> mcp
    mcp -. "REST JSON" .-> papi
    mcp -. "SELECT only, role hbntory_readonly" .-> db
```

**مسار سؤال من العميل:**

1. الصفحة ترسل `POST /api/ask` إلى `ai_service`.
2. الـagent يجيب قائمة الأدوات من الـMCP.
3. النموذج يختار الأداة المناسبة، والـagent يستدعيها عبر الـMCP. مثلاً `find_branches_with_product` أو `find_branches_for_order`.
4. الـMCP يقرأ من الـProduct API أو من PostgreSQL بحساب **للقراءة فقط**.
5. النموذج يكتب الرد من نتيجة الأداة فقط.

نقطتان مهمتان:
- الـagent ما عنده أي اتصال مباشر بقاعدة البيانات أو الـAPI.
- حساب "أي فرع أزور" يصير في الكود داخل أداة MCP، مو في النموذج.

## خطوات التجهيز من الصفر

**المتطلبات:**

| المتطلب | لماذا | التثبيت |
|---|---|---|
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) | كل الخدمات | ثبّته وشغّله، وتأكد بـ`docker info` |
| [Ollama](https://ollama.com/download) والنموذج `qwen3:8b` (حوالي 5 GB، ويحتاج 8 GB RAM فاضية تقريباً) | الـAI agent (بدون مفتاح) | أدناه |
| أو بدل Ollama: مفتاح Groq **مجاني** | ردود بثوانٍ، وما يحتاج ذاكرة على جهازك | `LLM_PROVIDER=groq` و`GROQ_API_KEY` في `.env` ([الخطوات](#مفتاح-groq-المجاني)) |
| أو: مفتاح Anthropic (مدفوع) | ردود أسرع وأدق | `LLM_PROVIDER=anthropic` و`ANTHROPIC_API_KEY` في `.env` |
| Python 3.12 (اختياري) | تشغيل الاختبارات وسكربتات التجربة فقط | |

**الخطوات** (من PowerShell داخل مجلد المشروع):

1. انسخ ملف الإعدادات:

   ```powershell
   Copy-Item .env.example .env
   ```

   افتح `.env` وعبّ **كل القيم الفاضية** بقيم من اختيارك. ما فيه كلمات مرور جاهزة، عشان ما تكون كلمة مرور منشورة على GitHub:
   - `POSTGRES_PASSWORD` و`DB_READONLY_PASSWORD`: قاعدة البيانات.
   - `BACKOFFICE_SECRET_KEY`: توقيع الـsession.
   - `ADMIN_PASSWORD` و`DEMO_USER_PASSWORD`: كلمات مرور الحسابات التجريبية، 8 أحرف على الأقل. **هذي اللي تدخل فيها لوحة الموظفين.**

   لو نسيت قيمة، `docker compose up` يوقف برسالة واضحة باسمها (`set ADMIN_PASSWORD in .env`). ولو فيها كلمة `change-me` من نسخة قديمة، الـseed والـbackoffice يرفضونها.

   ملف `.env` لا يُرفع إلى git. ولتوليد قيمة عشوائية:

   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(18))"
   ```

2. ثبّت Ollama ونزّل النموذج (مرة واحدة):

   ```powershell
   winget install -e --id Ollama.Ollama
   ```

   بعد التثبيت **افتح نافذة PowerShell جديدة**، لأن الأمر `ollama` ما يظهر في النافذة القديمة. ثم:

   ```powershell
   ollama pull qwen3:8b
   ```

   المثبّت يشغّل تطبيق Ollama في شريط المهام تلقائياً. أغلقه (كليك يمين على الأيقونة ← **Quit Ollama**) قبل الخطوة 4، لأن `ollama serve` يحتاج نفس المنفذ 11434.

   في أجهزة فريقنا، Ollama ونماذجه على D: (انظر [مساحة القرص](#مساحة-القرص)).

3. ابنِ كل الخدمات وشغّلها:

   ```powershell
   docker compose up -d --build
   ```

   أول مرة تأخذ دقائق لتنزيل الصور. بعدها تأكد أن الست كلها `healthy`، وهذا ياخذ حوالي 30 ثانية:

   ```powershell
   docker compose ps
   ```

4. شغّل النموذج في نافذة PowerShell منفصلة واتركها مفتوحة ([التفاصيل](#تشغيل-ollama)):

   ```powershell
   ollama serve
   ```

5. تأكد أن كل شيء متصل. لازم ترجع `"llm":"ok"` و`"mcp":"ok (8 tools)"`:

   ```powershell
   curl.exe "http://localhost:8001/health?deep=true"
   ```

6. افتح الـBackoffice على http://localhost:8000، وصفحة العميل على http://localhost:8080.

## كيف أشغّل كل خدمة

**الأمر الموحد** يشغّل الخدمات الست (كل شيء ما عدا Ollama):

```powershell
docker compose up -d
```

| الخدمة في compose | المنفذ على جهازك (`127.0.0.1` فقط) | المتغير في `.env` | داخل شبكة compose | الـhealthcheck |
|---|---|---|---|---|
| `backoffice` | 8000 | `BACKOFFICE_HOST_PORT` | `backoffice:8000` | `GET /health` |
| `client_web` | 8080 | `CLIENT_WEB_HOST_PORT` | `client_web:80` | `GET /` |
| `ai_service` | 8001 | `AI_SERVICE_HOST_PORT` | `ai-service:8001` | `GET /health` |
| `product_mcp_server` | 8002 | `MCP_HOST_PORT` | `product-mcp-server:8002/mcp` | `GET /health` |
| `external-products-api` | 5001 | `PRODUCTS_API_HOST_PORT` | `external-products-api:5000` | `GET /health` |
| `db` | غير منشور (عند الحاجة: 5432) | `DB_HOST_PORT` | `db:5432` | `pg_isready` |

**كل المنافذ على `localhost` فقط:** كل منفذ مربوط على `127.0.0.1` في `docker-compose.yml`، مثلاً `"127.0.0.1:${BACKOFFICE_HOST_PORT:-8000}:8000"`.
- يعني الخدمات تفتح من جهازك فقط (`http://localhost:...`)، وما يقدر يوصلها أي جهاز ثاني على نفس الشبكة. وهذا مهم خصوصاً لقاعدة البيانات على 5432.
- الخدمات تكلّم بعضها بأسمائها داخل شبكتها (العمود "داخل شبكة compose")، فالربط هذا ما يأثر عليها.
- **ثلاث شبكات منفصلة (ADR-017):**
  - **شبكة الخلفية (`backend_net`):** قاعدة البيانات ولوحة الموظفين وواجهة المنتجات وخادم الأدوات.
  - **شبكة الذكاء الاصطناعي (`ai_net`):** خدمة الذكاء الاصطناعي وخادم الأدوات.
  - **شبكة الصفحة (`web_net`):** صفحة العميل وحدها.

  يعني الذكاء الاصطناعي **ما عنده أي مسار شبكي لقاعدة البيانات**، وخادم الأدوات هو الجسر الوحيد. والتفاصيل في [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#31-شبكات-docker-فصل-الذكاء-الاصطناعي-عن-قاعدة-البيانات-adr-017).

<a id="قاعدة-البيانات-من-جهازك"></a>
**قاعدة البيانات من جهازك:** منفذها (5432) **غير منشور افتراضياً**، لأن Docker يخلي أي حاوية توصل لأي منفذ منشور، حتى الذكاء الاصطناعي. لو تحتاجه لأداة مثل (psql)، أو لاختبارات الـbackoffice (integration)، أو لتشغيل خدمة برا Docker، افتحه وقتها بس:

```powershell
docker compose -f docker-compose.yml -f docker-compose.dbport.yml up -d db
```

وسكّره بعد ما تخلص:

```powershell
docker compose up -d db
```
- **إذا تبين تفتح المشروع من جهاز ثاني** (مثلاً جوال على نفس الـWi-Fi): هذا مقفل عمداً. عشان صفحة العميل تشتغل من جهاز ثاني، تحتاج ثلاث تعديلات:
  1. تشيل `127.0.0.1:` من منفذي 8080 و8001 في `docker-compose.yml`.
  2. تغيّر `apiUrl` في `client_web/static/config.js` إلى عنوان جهازك بدل `localhost`.
  3. تضيف عنوان الصفحة الجديد إلى `CORS_ALLOWED_ORIGINS` في خدمة `ai_service` داخل `docker-compose.yml`.

  ولا تفتح قاعدة البيانات (5432) أبداً.

**ترتيب التشغيل:** compose يتكفل فيه.
- `backoffice` ينتظر `db`.
- `product_mcp_server` ينتظر `db` والـAPI.
- `ai_service` ينتظر الـMCP.

<a id="تشغيل-ollama"></a>
**تشغيل Ollama:**
- `ai_service` يوصله على `http://host.docker.internal:11434`.
- لا تشغّل تطبيق Ollama من شريط المهام، لأنه ينزّل تحديثات كبيرة على C:. شغّل الخادم وحده في نافذة خاصة:

```powershell
ollama serve
```

في أجهزة فريقنا البرنامج والنماذج على D:، فالأمر:

```powershell
$env:OLLAMA_MODELS = 'D:\ollama\models'; & 'D:\Apps\Ollama\ollama.exe' serve
```

- **إيقافه:** `Ctrl+C` في نفس النافذة.
- **لو Ollama متوقف:** باقي الخدمات تشتغل عادي، وصفحة العميل تعرض "خدمة الذكاء الاصطناعي غير متاحة حالياً".
<a id="مفتاح-groq-المجاني"></a>
- **التبديل إلى Groq (مجاني وسريع):**
  1. افتح https://console.groq.com وسجّل دخول (حساب مجاني، بدون بطاقة).
  2. من القائمة **API Keys** اضغط **Create API Key**، واكتب اسم مثل `hbntory`، وانسخ المفتاح. **يظهر مرة وحدة بس.**
  3. في `.env` حط `GROQ_API_KEY=<المفتاح>` و`LLM_PROVIDER=groq`. ولا تحط المفتاح في أي ملف ثاني: `.env` بس، وهو ما يُرفع إلى git.
  4. شغّل `docker compose up -d ai_service`، وتأكد إن `curl.exe "http://localhost:8001/health?deep=true"` يرجع `"provider":"groq"` و`"llm":"ok"`.

  النموذج الافتراضي `qwen/qwen3.8-27b` (`GROQ_MODEL`). **حدود الباقة المجانية صغيرة:** حوالي 7,000 token دخل بالدقيقة، و100 طلب باليوم. وكل سؤال يستهلك 2 إلى 3 طلبات (حوالي 7,500 token). يعني **سؤال واحد تقريباً بالدقيقة**. إذا وصلت للحد، الخدمة تنتظر وتعيد المحاولة تلقائياً لو الانتظار قصير، وإلا تعرض للعميل "الخدمة مشغولة، حاول بعد دقيقة" بدل ما تطيح. التفاصيل في [docs/AI_SERVICE.md](docs/AI_SERVICE.md#8-النموذج-المستخدم-وكيف-تبدّله).
- **التبديل إلى Claude:** حط `LLM_PROVIDER=anthropic` و`ANTHROPIC_API_KEY` في `.env`، ثم `docker compose up -d ai_service`. النموذج الافتراضي `claude-haiku-5-5`. التفاصيل في [docs/AI_SERVICE.md](docs/AI_SERVICE.md#8-النموذج-المستخدم-وكيف-تبدّله).

**التشغيل المحلي بدون Docker للتطوير:** طريقة إنشاء الـvenv والتشغيل والاختبارات لكل خدمة:
- الـBackoffice: [backoffice/README.md](backoffice/README.md)
- الـMCP: [docs/MCP.md](docs/MCP.md)
- الـAI service: [docs/AI_SERVICE.md](docs/AI_SERVICE.md#10-التشغيل-والتجربة)
- صفحة العميل: [docs/CLIENT_WEB.md](docs/CLIENT_WEB.md#8-التشغيل)

## كيف أجهّز قاعدة البيانات

**ما يحتاج تسوي شي يدوي.** عند كل تشغيل لحاوية `backoffice`، السكربت [backoffice/docker-entrypoint.sh](backoffice/docker-entrypoint.sh) يسوي التالي:

1. يطبّق الـ**migrations** بـAlembic: `flask --app wsgi db upgrade`. هذا ينشئ الجداول `branches` و`users` و`stock` مع قيودها، ويعطي حساب القراءة فقط صلاحية `SELECT` على `branches` و`stock` فقط.
2. يشغّل الـ**seed** إذا كانت القاعدة فاضية فقط: `flask --app wsgi seed --if-empty`. إذا فيها بيانات يطبع `seed skipped` ولا يلمسها.

**وش ينشئ الـseed:**
- أدمن واحد.
- 3 فروع: Riyadh Center وJeddah Corniche وDammam Waterfront.
- موظف لكل فرع.
- مخزون تجريبي بـSKUs حقيقية من الكتالوج.

تأكد من النتيجة:

```powershell
docker compose logs backoffice
```

```powershell
docker compose exec db psql -U hbntory_app -d hbntory -c "select name from branches"
```

**كلمات المرور:**
- الـseed يقرأها من `.env` (`ADMIN_PASSWORD` و`DEMO_USER_PASSWORD`)، ويحفظها **hashed بـscrypt** فقط.
- ما فيه أي كلمة مرور مكتوبة في الكود.

**إعادة الـseed:** إذا غيّرت كلمات المرور في `.env` بعد أول تشغيل، الـseed ما يعيد كتابتها لأن القاعدة مو فاضية. عندك خياران:
- تغيّرها من صفحة الأدمن.
- تبدأ من جديد: `docker compose down -v` ثم `docker compose up -d`. هذا **يحذف كل بيانات القاعدة**.

قاعدة البيانات بالتفصيل (الجداول، والقيود، ورسم ER، وقواعد التحقق) في [docs/DATABASE.md](docs/DATABASE.md).

## كيف أدخل الـBackoffice

افتح **http://localhost:8000**. أي صفحة بدون تسجيل دخول تحوّلك لصفحة الدخول.

| الحساب | اسم المستخدم | كلمة المرور |
|---|---|---|
| الأدمن | قيمة `ADMIN_USERNAME` في `.env` (الافتراضي `admin`) | قيمة `ADMIN_PASSWORD` في `.env` |
| موظف فرع Riyadh Center | `riyadh_user` | قيمة `DEMO_USER_PASSWORD` في `.env` |
| موظف فرع Jeddah Corniche | `jeddah_user` | قيمة `DEMO_USER_PASSWORD` |
| موظف فرع Dammam Waterfront | `dammam_user` | قيمة `DEMO_USER_PASSWORD` |

**صلاحية كل دور.** الـbackend هو اللي يفرضها في كل route، مو الواجهة:

| الدور | المسموح | الممنوع (403) |
|---|---|---|
| الأدمن | عرض المستخدمين مع فلتر المحذوفين. إنشاء موظف لفرع. تعديل الاسم والفرع. تغيير كلمة المرور (ينهي جلسات المستخدم). الحذف الناعم. الاسترجاع | كل صفحات وعمليات المخزون. حذف نفسه. تغيير دوره. إنشاء أدمن ثانٍ |
| موظف الفرع | عرض مخزون فرعه مع أسماء وأسعار المنتجات من الـAPI. الاستعلام بالـSKU أو الاسم. الإضافة: منتج من الكتالوج غير متوقف، وعدد صحيح موجب. السحب: لا يتجاوز المتوفر | صفحات الأدمن. أي فرع غير فرعه، والفرع ياخذه الـbackend من حسابه ولا يقبله من الفورم أو الرابط |
| المستخدم المحذوف | لا شيء | تسجيل الدخول، وأي طلب من جلسة مفتوحة |

صفحات الـBackoffice: [docs/BACKOFFICE.md](docs/BACKOFFICE.md). المصادقة والصلاحيات: [docs/AUTH.md](docs/AUTH.md). واللقطات: [docs/TEST_EVIDENCE.md](docs/TEST_EVIDENCE.md#لقطات-الشاشة).

## كيف أستخدم واجهة العميل

افتح **http://localhost:8080**، ولازم يكون Ollama شغّال أو Claude مفعّل. ما فيه تسجيل دخول.

- اكتب سؤالك واضغط **Enter** أو "اسأل"، أو اختر زر من الأمثلة.
- كل سؤال يُجاب لوحده، والصفحة ما ترسل الأسئلة السابقة.
- الحد 500 حرف.
- أثناء الانتظار يظهر عدّاد ثوانٍ وزر "إلغاء".
- لو صار خطأ، يظهر زر "أعد المحاولة".

**أمثلة الأسئلة المدعومة:**

| النوع | مثال |
|---|---|
| تفاصيل منتج | أعطني تفاصيل HB-LAP-1001 · وش مواصفات الماوس اللاسلكي؟ |
| أي فرع فيه منتج | أي فرع فيه SSD 1TB؟ · Which branch has HB-KBD-4101? |
| منتجات فرع | وش المنتجات في فرع جدة؟ · What does Riyadh Center have? |
| منتجات قربت تخلص في فرع | وش اللي قرب يخلص في فرع الرياض؟ · Which products have less than 5 left in the Jeddah branch? |
| قائمة مشتريات (أي فرع أزور) | أبغى 3 من HB-LAP-1001 و 2 من HB-MON-2101 و 4 من HB-KBD-4101، أي فرع أزور؟ · I want 2 wireless mice and 3 external SSD 1TB |

**الأسئلة غير المدعومة:**
- أي سؤال خارج المنتجات والمخزون والفروع (سياسة، رياضة، برمجة، أسعار منافسين) ياخذ رد ثابت يشرح وش تقدر تسأل عنه.
- المنتج غير الموجود ياخذ "غير موجود" بدل معلومات مخترعة.

**الوقت المتوقع للرد** (النموذج المحلي `qwen3:8b` على CPU بدون GPU):

| السؤال | الوقت |
|---|---|
| أول سؤال بعد تشغيل Ollama (تحميل النموذج) | 1.5 إلى 2 دقيقة |
| تفاصيل منتج، أو أي فرع فيه منتج، أو قائمة مشتريات | 20 إلى 60 ثانية (وأحياناً حتى دقيقتين) |
| منتجات فرع (خطوات أكثر) | حوالي 1.5 دقيقة |
| سؤال خارج النطاق | ثانيتان |
| مع Groq المجاني (`LLM_PROVIDER=groq`) | 3 إلى 6 ثوانٍ (متوسط 4 ث في التقييم)، وسؤال واحد تقريباً بالدقيقة بسبب حدود الباقة المجانية |
| مع Claude Haiku (`LLM_PROVIDER=anthropic`) | ثوانٍ |

المتصفح ينتظر حتى 5 دقائق، ثم يعرض "انتهى وقت الانتظار". التفاصيل في [docs/CLIENT_WEB.md](docs/CLIENT_WEB.md) و[docs/AI_SERVICE.md](docs/AI_SERVICE.md).

## أهم القرارات التقنية

كل قرار مع البدائل والـtrade-offs في [docs/DECISIONS.md](docs/DECISIONS.md).

| القرار | الاختيار | السبب باختصار | ADR |
|---|---|---|---|
| واجهة الـBackoffice | SSR بـFlask + Jinja2 | أبسط، وتشتغل بدون JavaScript، والصلاحيات كلها في الخادم | [001](docs/DECISIONS.md#adr-001-واجهة-الـbackoffice-بـssr-flask--jinja2) |
| صفحة العميل ↔ الـAI | REST وstateless | كل سؤال مستقل، فما يحتاج WebSocket | [002](docs/DECISIONS.md#adr-002-التواصل-بين-الـclient-والـai-service-عبر-rest-stateless) |
| الـAI ↔ الـMCP | Streamable HTTP | كل واحد خدمة مستقلة في Docker | [003](docs/DECISIONS.md#adr-003-transport-بين-الـai-service-والـmcp-server-هو-streamable-http) |
| وصول الـAI للمخزون | أدوات MCP محددة للقراءة فقط بحساب `hbntory_readonly`، بدون SQL حر | أقل صلاحية، وما يقدر يقرأ `users` أو يكتب | [004](docs/DECISIONS.md#adr-004-وصول-الـai-إلى-المخزون-عبر-توسيع-mcp-server-الخاص-بنا) |
| قاعدة البيانات | PostgreSQL، وSQLite للاختبارات السريعة | قيود CHECK وحسابات بصلاحيات مختلفة | [005](docs/DECISIONS.md#adr-005-قاعدة-البيانات-postgresql-و-sqlite-للاختبارات) |
| كلمات المرور | scrypt من Werkzeug | بطيئة عمداً ومع salt | [006](docs/DECISIONS.md#adr-006-الـhashing-لكلمات-المرور-بـwerkzeug-scrypt) |
| بيانات المنتجات | ما نخزنها، والـSKU هو المعرّف، والإضافة ترفض إذا الـAPI متوقف (fail closed) | مصدر واحد للحقيقة | [007](docs/DECISIONS.md#adr-007-بيانات-المنتجات-لا-تخزين-والـsku-معرّف-وfail-closed-عند-الإنشاء) |
| "أي فرع أزور" | حساب حتمي داخل أداة MCP | النموذج الصغير يغلط في الحساب | [008](docs/DECISIONS.md#adr-008-مطابقة-الطلب-المتعدد-مع-الفروع-تتم-بحساب-حتمي-داخل-أداة-mcp) |
| الـagent | agent واحد مع tool use | كافي لأربعة أنواع أسئلة، وأسهل للمراقبة | [009](docs/DECISIONS.md#adr-009-agent-واحد-مع-tool-use) |
| التحقق من المخزون | في طبقة service، وقيود الـDB خط حماية ثانٍ | رسائل واضحة، ومستحيل تصير الكمية سالبة | [014](docs/DECISIONS.md#adr-014-قواعد-التحقق-من-المخزون-في-طبقة-service-وقيود-الـdb-خط-حماية-ثانٍ) |
| النموذج | Ollama محلي افتراضياً، وClaude بالتبديل | مجاني وبدون مفتاح، والبيانات ما تطلع من الجهاز | [015](docs/DECISIONS.md#adr-015-نموذج-ذكاء-اصطناعي-محلي-ollama-افتراضياً-ومزوّد-قابل-للتبديل) |
| اتصال الصفحة بالـAI | مباشر من المتصفح مع CORS وCSP | أبسط من reverse proxy | [016](docs/DECISIONS.md#adr-016-الصفحة-تكلّم-الـai-service-مباشرة-cors-بدل-reverse-proxy) |

## القيود المعروفة

- **بطء النموذج المحلي:** الرد ياخذ من 20 ثانية إلى دقيقتين على CPU. يحتاج حوالي 6 GB من الذاكرة وقت التشغيل، فوق Docker. على جهاز بذاكرة 16 GB، الجهاز يبطأ وقت تشغيل النموذج. الحل: أوقف Ollama بعد العرض، أو استخدم Claude.
- **حدود Groq المجاني:** حوالي 7,000 token دخل بالدقيقة و100 طلب باليوم، يعني سؤال واحد تقريباً بالدقيقة. لو تجاوزنا الحد، العميل يشوف "الخدمة مشغولة، حاول بعد دقيقة". ومع Groq الأسئلة وبيانات المخزون تُرسل لخدمة سحابية.
- **دقة النموذج الصغير:** `qwen3:8b` يجاوب صح على الأنواع الأربعة في تجاربنا ([docs/AI_SERVICE.md](docs/AI_SERVICE.md))، لكن مع ذلك:
  - **الصياغة:** ممكن تختلف من مرة لمرة، وأحياناً يسأل سؤال توضيح بدل ما يبحث.
  - **وش يمنع المعلومات الغلط:**
    - الحمايات في الكود: رفض الـSKU المخترع، وتصحيح أسماء الفروع.
    - البيانات نفسها تجي من الأدوات.
  - **الحمايات ما تغطي كل خطأ لغوي.**
- **إضافة المخزون تُرفض إذا الـProduct API متوقف:** لأننا ما نقدر نتحقق أن المنتج موجود وغير متوقف.
  - صفحة المخزون تظل تعرض الـSKU والكمية مع تنبيه.
  - السحب يشتغل عادي.
- **الأسئلة مستقلة:** ما فيه ذاكرة محادثة. سؤال مثل "وكم سعره؟" بعد سؤال سابق ما يفهمه.
- **البحث بالعربي:** أسماء المنتجات في الكتالوج بالإنجليزي. النموذج يترجم الكلمة قبل البحث ("الماوس اللاسلكي" تصير wireless mouse)، وهذا ينجح مع الكلمات الشائعة بس.
- **بيئة تطوير، مو إنتاج:**
  - ما فيه SSL، وهذا حسب المتطلبات.
  - قيم `.env.example` تجريبية.
  - CORS مضبوط على `http://localhost:8080` فقط. وكل المنافذ مربوطة على `127.0.0.1`، فالمشروع يفتح من الجهاز نفسه فقط. أي عنوان ثاني للصفحة يحتاج تعديل `CORS_ALLOWED_ORIGINS` لخدمة `ai_service` في `docker-compose.yml`.
- **أدمن واحد فقط:** هذا حسب المتطلبات. ما فيه صفحة "نسيت كلمة المرور". إذا ضاعت كلمة مروره، الحل في بيئة التجربة إعادة إنشاء القاعدة (`docker compose down -v` ثم `up`)، وهذا يعيد الـseed بقيمة `ADMIN_PASSWORD`.

## الميزات الإضافية

ميزات سويناها فوق المطلوب:

**حمايات الذكاء الاصطناعي:**
- **حماية الـSKU المخترع:** إذا النموذج استدعى أداة بـSKU ما ظهر في السؤال ولا في نتيجة أداة سابقة، الطلب ينرفض. ونفس الشي لو كتبه في الرد. ([AI_SERVICE.md](docs/AI_SERVICE.md))
- **تصحيح أسماء الفروع والمنتجات** في الرد، عشان تنكتب زي ما رجعت من الأداة بالضبط. ومسح أي كلمات داخلية مثل أسماء الأدوات والأخطاء التقنية.
- **سجل الأدوات المستدعاة:** كل استدعاء ينسجل في الـlogs (اسم الأداة، المدخلات، المدة، نجح أو فشل). ومع `AI_DEBUG=true` الرد يتضمن `tool_calls`، وصفحة العميل تعرضها تحت "الأدوات المستخدمة".
- **التبديل لنموذج سحابي** (Groq مجاناً، أو Claude) بمتغير واحد في `.env`، بدون تعديل الكود.

**قاعدة البيانات والصلاحيات:**
- **عزل شبكي للذكاء الاصطناعي (ADR-017):** خدمة الذكاء الاصطناعي في شبكة منفصلة (`ai_net`) ما فيها قاعدة البيانات، وخادم الأدوات هو الجسر الوحيد. وفيه اختبار يتأكد من داخل الحاوية إن الاتصال بقاعدة البيانات يفشل.
- **حساب القراءة فقط** `hbntory_readonly` للـMCP: يقرأ `branches` و`stock` فقط، ومرفوض على `users` وعلى أي كتابة. فيه اختبار integration يتأكد من هذا.
- **أداة "أي فرع أزور"** تقترح أقل عدد فروع لو ما فيه فرع واحد يغطي الطلب، وتوضح الناقص.
- **الاسترجاع بعد الحذف الناعم** من صفحة الأدمن.
- **إنهاء جلسات المستخدم** فوراً عند تغيير كلمة مروره أو حذفه.
- **الـmigrations والـseed تلقائية** عند تشغيل الحاوية، والـseed آمن لو تكرر (idempotent).

**الواجهات:**
- **الإنجليزي داخل النص العربي:** الـSKUs والأسماء الإنجليزية تنعرض باتجاه صحيح. وصفحة العميل تعرض الرد بـ`textContent` فقط، عشان ما يصير XSS.
- **فحص عميق للصحة:** `GET /health?deep=true` في `ai_service` يتأكد من النموذج والـMCP.

## Docker: الأوامر وحل المشاكل

### الأوامر الأساسية

| الغرض | الأمر |
|---|---|
| تشغيل كل الخدمات | `docker compose up -d` |
| إعادة البناء بعد تغيير ملفات أي خدمة | `docker compose up -d --build` |
| إعادة بناء خدمة واحدة | `docker compose up -d --build backoffice` |
| الحالة والـhealth | `docker compose ps` |
| متابعة الـlogs | `docker compose logs -f` أو `docker compose logs -f backoffice` |
| إيقاف الخدمات (البيانات تبقى) | `docker compose down` |
| إيقاف ومسح بيانات PostgreSQL نهائياً | `docker compose down -v` |
| فتح psql | `docker compose exec db psql -U hbntory_app -d hbntory` |
| إعادة تشغيل خدمة | `docker compose restart db` |

> `docker compose down -v` يحذف الـvolume `hbntory_pgdata` وكل بيانات قاعدة البيانات. استخدمه فقط عندما تريد البدء من جديد.

### محاكاة أعطال الـProduct API

| الحالة | الطلب |
|---|---|
| منتج غير موجود (404) | `curl.exe http://localhost:5001/api/v1/products/UNKNOWN-SKU` |
| الخدمة متوقفة (503) | `curl.exe "http://localhost:5001/api/v1/products?force_error=true"` |
| بطء (حتى 3000ms) | `curl.exe "http://localhost:5001/api/v1/products?simulate_delay_ms=3000"` |
| بطء دائم لكل الطلبات | `PRODUCTS_API_LATENCY_MS=2000` في `.env`، ثم `docker compose up -d` |
| منتج discontinued | `curl.exe http://localhost:5001/api/v1/products/HB-OLD-1301` |

### حل المشاكل الشائعة

| المشكلة | السبب والحل |
|---|---|
| `error during connect` أو `Cannot connect to the Docker daemon` | Docker Desktop غير شغّال. شغّله وانتظر حتى يظهر "Engine running"، ثم أعد `docker info`. |
| `Bind for 0.0.0.0:5432 failed: port is already allocated` | منفذ مستخدم من برنامج آخر (مثل PostgreSQL مثبّت على الجهاز). غيّر `DB_HOST_PORT` أو `PRODUCTS_API_HOST_PORT` في `.env`، ثم `docker compose up -d`. |
| `set POSTGRES_PASSWORD in .env` | ملف `.env` غير موجود أو ناقص. انسخه من `.env.example`. |
| غيّرت كلمة المرور في `.env` لكن الاتصال يفشل بـ`password authentication failed` | PostgreSQL يقرأ كلمات المرور وسكربت `db/init/` **فقط عند إنشاء الـvolume أول مرة**. إما غيّرها بـ`ALTER ROLE` داخل psql، أو امسح البيانات بـ`docker compose down -v` ثم `up` من جديد. |
| حساب القراءة فقط غير موجود | نفس السبب: الـvolume كان موجوداً قبل إضافة السكربت. الحل: `docker compose down -v` ثم `docker compose up -d`. |
| `/docker-entrypoint-initdb.d/01-readonly-role.sh: not found` أو `$'\r': command not found` | الملف حُفظ بنهايات أسطر Windows (CRLF). ملف `.gitattributes` يمنع ذلك في git. إذا عدّلته يدوياً احفظه بـLF (في VS Code: أسفل يمين الشاشة CRLF ← LF). |
| الحالة `unhealthy` أو `starting` لفترة طويلة | اقرأ السبب: `docker compose logs db` أو `docker compose logs external-products-api`. |
| رسالة `FATAL: the database system is shutting down` في أول تشغيل | طبيعية: الـhealthcheck صادف الخادم المؤقت الذي يشغّله PostgreSQL لسكربتات الإعداد. تجاهلها إذا أصبحت الحالة `healthy`. |
| `ports are not available: ... bind: An attempt was made to access a socket in a way forbidden by its access permissions` | Windows حاجز مجموعة منافذ لـHyper-V وWSL (يصير أحياناً بعد إعادة التشغيل). عشان تتأكد: `netsh interface ipv4 show excludedportrange protocol=tcp`، ولو منفذنا داخل نطاق محجوز، افتح PowerShell **كـAdministrator** وشغّل `net stop winnat` ثم `net start winnat`، وبعدها `docker compose up -d`. أو غيّر المنفذ في `.env` (مثل `PRODUCTS_API_HOST_PORT`). |
| `ollama serve` يعطي `bind: Only one usage of each socket address` | تطبيق Ollama شغّال في شريط المهام ومأخذ المنفذ 11434. أغلقه (كليك يمين ← **Quit Ollama**)، ثم أعد `ollama serve`. |
| صفحة العميل تعرض "خدمة الذكاء الاصطناعي غير متاحة حالياً" | Ollama متوقف أو النموذج ما انتزّل. شغّل `ollama serve`، وتأكد بـ`ollama list` أن `qwen3:8b` موجود، ثم `curl.exe "http://localhost:8001/health?deep=true"` لازم يرجع `"llm":"ok"`. |
| `docker compose ps` ما يعرض `backoffice` أو حالته `unhealthy` | اقرأ `docker compose logs backoffice`. أشهر الأسباب: قيمة ناقصة في `.env` (يظهر `set BACKOFFICE_SECRET_KEY in .env` أو مثلها)، أو كلمة مرور أقصر من 8 أحرف في `ADMIN_PASSWORD` أو `DEMO_USER_PASSWORD`. |
| `curl` في PowerShell يعطي نتيجة غريبة | في Windows PowerShell 5.1 الأمر `curl` اختصار لـ`Invoke-WebRequest`. استخدم `curl.exe`. |
| `git clone` يفشل بـ`Filename too long` أو `bad object HEAD` | المسار طويل جداً على Windows. شغّل `git config --global core.longpaths true`، أو ضع المشروع في مسار أقصر (مثل `D:\dev\hbntory`، المسار الذي نستخدمه). |
| حاوية قديمة باسم `hbntory-external-products-api` | من تشغيل سابق لـ`docker-compose.yml` الخاص بمستودع الـAPI نفسه. لا تتعارض مع مشروعنا لأنها متوقفة، ويمكن حذفها بـ`docker rm hbntory-external-products-api`. |

## مساحة القرص

القرص C: في أجهزتنا صغير. كل ما يخص المشروع يجب أن يكون على D:. ما زاد عن ذلك (Docker وpagefile) يُنقل يدوياً بالخطوات أدناه.

### أين يُحفظ كل شيء

| العنصر | المكان | الإعداد |
|---|---|---|
| المشروع والـvenvs | `D:\dev\hbntory` (كل خدمة لها `.venv` داخل مجلدها) | لا شيء |
| كاش pip | `D:\cache\pip` | متغير المستخدم `PIP_CACHE_DIR` |
| كاش npm | `D:\cache\npm` | `npm config set cache D:\cache\npm` (يُحفظ في `C:\Users\<user>\.npmrc`) |
| Ollama (البرنامج) | `D:\Apps\Ollama` | يُثبّت بـ`--location` |
| نماذج Ollama (حوالي 5 GB لكل نموذج) | `D:\ollama\models` | متغير المستخدم `OLLAMA_MODELS` |
| صور Docker والـvolumes (قاعدة البيانات) | افتراضياً `C:\Users\<user>\AppData\Local\Docker\wsl\disk\docker_data.vhdx` | **انقله يدوياً** (أدناه) |
| `pagefile.sys` | افتراضياً `C:\` (يكبر حتى 9 GB أو أكثر عند تشغيل النموذج مع Docker) | **انقله يدوياً** (أدناه) |

### 1. الكاش على D: (مرة واحدة لكل جهاز)

```powershell
New-Item -ItemType Directory -Force D:\cache\pip, D:\cache\npm
```

```powershell
setx PIP_CACHE_DIR D:\cache\pip
```

```powershell
npm config set cache D:\cache\npm
```

حذف الكاش القديم من C:

```powershell
python -m pip cache purge
```

```powershell
Remove-Item -Recurse -Force "$env:LOCALAPPDATA\npm-cache"
```

`setx` يسري على النوافذ الجديدة فقط: افتح PowerShell جديداً، ثم تأكد:

```powershell
python -m pip cache dir
```

```powershell
npm config get cache
```

### 2. Ollama على D: وبدون تحديث تلقائي

التثبيت والنماذج على D: (التفاصيل في [docs/AI_SERVICE.md](docs/AI_SERVICE.md#8-النموذج-المستخدم-وكيف-تبدّله)):

```powershell
setx OLLAMA_MODELS D:\ollama\models
```

```powershell
winget install -e --id Ollama.Ollama --location D:\Apps\Ollama
```

**التحديث التلقائي:** تطبيق Ollama في شريط المهام (`ollama app.exe`) ينزّل التحديثات وحده إلى `%LOCALAPPDATA%\Ollama\updates_v2` على C: (أكثر من 1 GB). لمنعه نهائياً، لا تشغّل تطبيق الشريط، وشغّل الخادم وحده:

1. أوقف تشغيله مع Windows: **Task Manager** ← **Startup apps** ← **Ollama** ← **Disable**. أو احذف الاختصار `Ollama.lnk` من المجلد `shell:startup` (اكتب `shell:startup` في Win+R).
2. إذا كان التطبيق يعمل الآن: كليك يمين على أيقونة Ollama في الشريط ← **Quit Ollama**.
3. إذا ظهر المجلد `%LOCALAPPDATA%\Ollama\updates_v2`، احذفه.
4. شغّل الخادم عندما تحتاجه (اترك النافذة مفتوحة):

   ```powershell
   $env:OLLAMA_MODELS = 'D:\ollama\models'; & 'D:\Apps\Ollama\ollama.exe' serve
   ```

### 3. نقل ملفات Docker إلى D: (من Docker Desktop)

ملف `docker_data.vhdx` يحتوي كل الصور والـcontainers وقاعدة بيانات PostgreSQL (الـvolume `hbntory_pgdata`). النقل يحافظ عليها.

1. أوقف خدمات المشروع: `docker compose down` (**بدون** `-v` حتى لا تُحذف البيانات).
2. أنشئ مجلداً فارغاً، مثل `D:\DockerDesktop`.
3. افتح **Docker Desktop** ← أيقونة الترس **Settings** ← **Resources** ← **Advanced** (في الإصدارات الأحدث مثل 4.103 اسمها **VM resources** مباشرة).
4. في **Disk image location** اضغط **Browse** واختر `D:\DockerDesktop`.
5. اضغط **Apply & restart**. Docker ينقل الملف ويعيد التشغيل. ينتظر دقائق حسب الحجم، ويحتاج D: مساحة فارغة أكبر من حجم الملف (حوالي 5 GB الآن).
6. تأكد:

   ```powershell
   docker info
   ```

   ثم `docker compose up -d` و`docker compose ps`، والبيانات يجب أن تكون كما هي.
7. تأكد أن الملف القديم اختفى من `%LOCALAPPDATA%\Docker\wsl\disk\` (Docker يحذفه بنفسه بعد النقل). الملف الجديد يكون في `D:\DockerDesktop\DockerDesktopWSL\disk\docker_data.vhdx`.

> لتصغير الملف لاحقاً: `docker builder prune` يحذف كاش البناء من داخله. والملف نفسه لا يصغر تلقائياً على Windows.

### 4. نقل pagefile.sys إلى D: (من إعدادات Windows)

يحتاج صلاحية Administrator وإعادة تشغيل.

1. Win+R، واكتب `SystemPropertiesAdvanced`، ثم Enter.
2. تحت **Performance** اضغط **Settings…** ← تبويب **Advanced** ← تحت **Virtual memory** اضغط **Change…**.
3. ألغِ **Automatically manage paging file size for all drives**.
4. اختر **D:** ← **System managed size** ← **Set**.
5. اختر **C:** ← **Custom size**: Initial `1024` وMaximum `2048` (حجم صغير يكفي لتقارير الأعطال)، أو **No paging file** ← **Set**. وافق على التحذير إن ظهر.
6. **OK**، ثم أعد تشغيل الجهاز.

### 5. اختياري: إيقاف الإسبات (يحرّر حوالي 6.8 GB)

ملف `C:\hiberfil.sys` حجمه بحجم جزء كبير من الذاكرة. إذا لا تستخدم Hibernate، افتح PowerShell **كـAdministrator**:

```powershell
powercfg /h off
```

(يوقف أيضاً Fast Startup. للإرجاع: `powercfg /h on`.)

### فحص سريع للمساحة

```powershell
Get-PSDrive C, D
```
