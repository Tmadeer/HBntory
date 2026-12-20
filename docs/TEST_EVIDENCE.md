# أدلة الاختبار (Task 7)

هذا الملف يجمع أربعة أشياء:
- الاختبارات الآلية لكل سيناريو حرج مطلوب في صفحة المشروع.
- نتائج كل الاختبارات لكل خدمة، مع أوامر تشغيلها.
- الاختبار اليدوي للمسار كامل.
- لقطات الشاشة.

> التاريخ: 2026-12-19. البيئة: Windows 11، وDocker Desktop، والنموذج المحلي `qwen3:8b` على Ollama (CPU بدون GPU).

## 1. السيناريوهات الحرجة

| # | السيناريو | الاختبار الآلي (الملف :: الاسم) | النتيجة |
|---|---|---|---|
| 1 | الموظف يضيف مخزون صحيح | `backoffice/tests/test_stock_pages.py::test_add_success` | ✅ نجح |
| 2 | الموظف يسحب مخزون صحيح | `backoffice/tests/test_stock_pages.py::test_withdraw_success` | ✅ نجح |
| 3 | الموظف ما يقدر يسحب أكثر من المتوفر | `backoffice/tests/test_stock_pages.py::test_withdraw_more_than_available`<br>`backoffice/tests/test_stock_service.py::test_withdraw_more_than_available` | ✅ نجح |
| 4 | الموظف ما يقدر يشتغل على فرع ثاني | `backoffice/tests/test_stock_pages.py::test_withdraw_from_another_branch_is_impossible`<br>`backoffice/tests/test_auth.py::test_branch_id_in_form_or_query_is_ignored_on_add` | ✅ نجح |
| 5 | الأدمن ينشئ مستخدم عادي | `backoffice/tests/test_admin_pages.py::test_create_branch_user` | ✅ نجح |
| 6 | الأدمن يحذف مستخدم حذف ناعم | `backoffice/tests/test_admin_pages.py::test_soft_delete_keeps_stock_and_blocks_login` | ✅ نجح |
| 7 | المستخدم المحذوف ما يقدر يدخل | `backoffice/tests/test_auth.py::test_soft_deleted_user_cannot_log_in_and_gets_the_same_message` | ✅ نجح |
| 8 | الأدمن ما يقدر يدير المخزون | `backoffice/tests/test_auth.py::test_admin_gets_403_on_stock_operations`<br>`backoffice/tests/test_stock_pages.py::test_admin_gets_403_on_every_stock_page` | ✅ نجح |
| 9 | تفاصيل المنتج تجي من الـAPI الخارجي | `product_mcp_server/tests/test_integration.py::test_get_product_and_not_found` (الـAPI الحقيقي)<br>`product_mcp_server/tests/test_product_tools.py::test_get_product_details`<br>`backoffice/tests/test_stock_pages.py::test_dashboard_joins_stock_with_catalog_in_one_request` | ✅ نجح |
| 10 | الـAI يجاوب وين يتوفر المنتج | `ai_service/tests/test_integration.py::test_scenario_10_ai_says_where_a_product_is` | ✅ نجح |
| 11 | الـAI يجاوب وش المنتجات في فرع | `ai_service/tests/test_integration.py::test_scenario_11_ai_lists_products_of_a_branch` | ✅ نجح |
| 12 | الـAI يعطي رد واضح للمنتج غير الموجود | `ai_service/tests/test_integration.py::test_scenario_12_ai_says_unknown_product_was_not_found` | ✅ نجح |
| 13 | الـAI يعطي رد واضح لما المعلومة غير متوفرة | `ai_service/tests/test_api.py::test_tool_error_reaches_the_model_and_answer_says_unavailable`<br>`ai_service/tests/test_api.py::test_mcp_down_gives_clear_503`<br>`ai_service/tests/test_api.py::test_llm_down_gives_clear_503`<br>`ai_service/tests/test_integration.py::test_model_down_gives_clear_503` (مع إيقاف Ollama فعلياً) | ✅ نجح |

**كيف تتحقق اختبارات الـAI (10 إلى 12) بدون ما تعتمد على صياغة النموذج:**
- **10 و11:** الاختبار يسأل الـMCP الحقيقي أولاً عن البيانات الصحيحة: الفروع والكميات لـ`HB-SSD-7101`، ومنتجات فرع Jeddah Corniche. بعدين يتأكد إن كل فرع وكمية أو SKU منها موجودة في رد الـAI.
- **12:** يتأكد من شيئين:
  - إن الأداة رجعت `product_not_found` (من حقل `tool_calls`).
  - إن الرد فيه كلمة "غير موجود" أو ما يشابهها، وما فيه أي سعر.
- **الاعتماد على Ollama:** هذي الاختبارات تتخطى نفسها إذا النموذج متوقف.

## 2. نتائج كل الاختبارات

آخر تشغيل كامل كان في 2026-12-19، وكل الخدمات `healthy` وOllama شغّال. **ما فيه أي اختبار فاشل.**

> بعد Task 8 انضافت 4 اختبارات للـbackoffice تخص أمر `demo-reset` (`tests/test_demo_reset.py`)، فصار مجموع الـbackoffice 240. وبعدها انضافت 20 اختبار unit للـai_service تخص تنظيف أسماء الحقول من الرد (`tests/test_answer_fields.py`)، فصار مجموع الـai_service 83، والكل 412.
>
> وبعدها انضافت أداة `get_low_stock` (سؤال "وش اللي قرب يخلص في فرع؟"):
> - **الـMCP:** 4 اختبارات جديدة في `tests/test_stock_tools.py`، فصار المجموع 85.
> - **الـai_service:** 6 اختبارات unit في `tests/test_low_stock.py`، واختبار integration (`test_ai_says_what_is_running_low_in_a_branch`)، فصار المجموع 90.
> - **الكل:** 423، وكلها ناجحة.
>
> وبعدها انضاف Groq كمزوّد ثالث للنموذج:
> - **الـai_service:** 11 اختبار unit في `tests/test_groq.py`، فصار المجموع 101.
> - **اختبارات الـintegration:** شُغّلت على Groq بفاصل دقيقة بين أسئلة النموذج (حد الباقة المجانية)، ونجحت.
> - **الكل:** 434، وكلها ناجحة.
>
> وبعدها انفصلت الشبكات (ADR-017):
> - **الـai_service:** 5 اختبارات عزل من نوع (integration) في `tests/test_network_isolation.py`، فصار المجموع 106. تتأكد من داخل حاوية `ai_service` إن قاعدة البيانات ما تنوصل لا بالاسم ولا بالعنوان المباشر، وإن خادم الأدوات يوصل.
> - **جُرّب إن الاختبار يكشف المشكلة:** لما فتحنا منفذ قاعدة البيانات، فشل اختبار العنوان المباشر برسالة واضحة، ولما سكّرناه نجح.
> - **الكل:** 439، وكلها ناجحة.

| الخدمة | unit | integration | المجموع |
|---|---|---|---|
| backoffice | 221 نجح | 19 نجح (PostgreSQL والـAPI الحقيقيان وحساب القراءة فقط) | **240 نجح** |
| product_mcp_server | 77 نجح | 8 نجح (الـAPI والقاعدة الحقيقيان عبر Streamable HTTP) | **85 نجح** |
| ai_service | 91 نجح (نموذج وهمي، ومنها Groq بـtransport وهمي) | 14 نجح و1 متخطّى على Groq (منها 5 اختبارات عزل الشبكة). والمتخطّى (النموذج غير متاح) نجح لما أوقفنا Ollama | **106 نجح** |
| client_web | | 8 نجح (nginx يخدم الصفحة و`config.js`) | **8 نجح** |
| **الكل** | | | **439 نجح، و0 فشل** |

**مدة اختبارات الـAI مع النموذج المحلي:**

| الاختبار | المدة |
|---|---|
| `test_scenario_10_ai_says_where_a_product_is` | 41 ثانية |
| `test_scenario_11_ai_lists_products_of_a_branch` | 102 ثانية |
| `test_scenario_12_ai_says_unknown_product_was_not_found` | 20 ثانية |
| `test_real_product_question_uses_mcp` | 40 ثانية |
| `test_out_of_scope_question` | 2 ثانية |

**الاختبارات المتخطّاة:**
- `test_model_down_gives_clear_503`: يحتاج Ollama **متوقف**، فيتخطى نفسه لما النموذج شغّال.
- اختبارات النموذج الست: تتخطى نفسها لما Ollama متوقف.

لهذا تشغّلت اختبارات الـAI مرتين: مرة مع Ollama شغّال ومرة مع Ollama متوقف، وكل الاختبارات نجحت في واحدة منهما على الأقل.

**أوامر التشغيل** (من جذر المشروع في PowerShell):

| الخدمة | الكل | unit فقط | integration فقط |
|---|---|---|---|
| backoffice | `cd backoffice; .\.venv\Scripts\python.exe -m pytest` | `... -m "not integration"` | `... -m integration` |
| product_mcp_server | `cd product_mcp_server; .\.venv\Scripts\python.exe -m pytest` | `... -m "not integration"` | `... -m integration` |
| ai_service | `cd ai_service; .\.venv\Scripts\python.exe -m pytest` | `... -m "not integration"` | `... -m integration` |
| client_web | `cd client_web; ..\ai_service\.venv\Scripts\python.exe -m pytest` | | |

**متطلبات الاختبارات:**
- **منفذ قاعدة البيانات (ADR-017):** اختبارات الـbackoffice من نوع (integration) تحتاج منفذ قاعدة البيانات مفتوحاً، لأنه غير منشور افتراضياً. افتحه بأمر (`docker compose -f docker-compose.yml -f docker-compose.dbport.yml up -d db`)، وسكّره بعدها بأمر (`docker compose up -d db`). واختبار العزل (`ai_service/tests/test_network_isolation.py`) يفشل عمداً لو كان المنفذ مفتوحاً، فشغّله بعد ما تسكّره.
- **اختبارات الـintegration:** تحتاج `docker compose up -d`، وتتخطى نفسها تلقائياً إذا Docker متوقف.
- **اختبارات الـAI:** تحتاج أيضاً `ollama serve`.
- **اختبارات الـbackoffice:** تنشئ قاعدة مؤقتة `hbntory_test` وتحذفها بعدها، فما تلمس بيانات التطوير.
- **إنشاء الـvenv لكل خدمة:** موضّح في [backoffice/README.md](../backoffice/README.md) و[MCP.md](MCP.md) و[AI_SERVICE.md](AI_SERVICE.md#10-التشغيل-والتجربة).

## 3. الاختبار اليدوي للمسار كامل

كل الخدمات شغّالة بـ`docker compose up -d`، والـBackoffice داخل Docker على gunicorn. Ollama شغّال على الجهاز.

| # | الخطوة | النتيجة الفعلية |
|---|---|---|
| 1 | الـProduct API | `curl.exe http://localhost:5001/health` رجع `{"status":"ok","products":40,"suppliers":5}` ✅ |
| 2 | القاعدة فيها البيانات | 3 فروع، و5 مستخدمين (أدمن، و3 موظفين، ومستخدم محذوف من التجارب)، ومخزون في الفروع الثلاثة. سجل الـbackoffice طبع `seed skipped: the database already has data`، يعني الـseed ما كرر شي ✅ |
| 3 | دخول الموظف | `riyadh_user` دخل وانفتحت صفحة "مخزون فرع Riyadh Center"، وفيها الأسماء والأسعار من الـAPI ([bo-02](screenshots/bo-02-employee-stock.jpg)) ✅ |
| 4 | الموظف يدير مخزون فرعه | أضاف 6 من `HB-SSD-7101`، وظهرت الرسالة "تمت إضافة 6 من HB-SSD-7101. الكمية الحالية في فرعك: 6" ([bo-03](screenshots/bo-03-add-form.jpg)، [bo-04](screenshots/bo-04-stock-added.jpg)). وحاول يسحب 10 فانرفض: "الكمية المتوفرة في فرعك غير كافية: المتوفر 6، والمطلوب 10" ([bo-05](screenshots/bo-05-withdraw-refused.jpg)) ✅ |
| 5 | دخول الأدمن وإدارة المستخدمين | قائمة المستخدمين مع الفرع والحالة وفلتر المحذوفين، والمستخدم المحذوف عليه زر "استرجاع" ([bo-06](screenshots/bo-06-admin-users.jpg)) ✅ |
| 6 | الأدمن على المخزون | `/stock/` رجع **403** "غير مسموح" ([bo-07](screenshots/bo-07-admin-403-on-stock.jpg)) ✅ |
| 7 | الـMCP يجيب المنتجات | `curl.exe "http://localhost:8001/health?deep=true"` رجع `"mcp":"ok (7 tools)"`. والأسئلة تحت جت أجوبتها من أدوات الـMCP (`get_product` و`find_branches_with_product` و`get_stock_by_branch` و`find_branches_for_order`) ✅ |
| 8 | الـAI يجاوب من المنتجات | "أعطني تفاصيل HB-LAP-1001": الاسم والقسم والسعر 799.0 USD والمورد والوزن، كلها من الـAPI، في 43 ثانية ([04](screenshots/04-product-details.jpg)) ✅ |
| 9 | الـAI يجاوب من المخزون | "وش المنتجات في فرع جدة؟": 4 منتجات بكمياتها الصحيحة في 96 ثانية ([06](screenshots/06-branch-products.jpg)). وقائمة المشتريات (3 لابتوب و2 شاشة و4 كيبورد): Riyadh Center يغطيها، في 113 ثانية ([07](screenshots/07-shopping-list.jpg)) ✅ |
| 10 | واجهة العميل تعرض الرد | كل الردود فوق انعرضت في http://localhost:8080 مع الوقت وعدد الأدوات. والمنتج غير الموجود `HB-XYZ-9999` رجع "غير موجود"، وسؤال البرمجة رجع الرد الثابت في ثانيتين ([08](screenshots/08-not-found-and-out-of-scope.jpg)) ✅ |

### ⭐ سيناريو يربط كل شي: من الـBackoffice إلى صفحة العميل

| الخطوة | قبل | بعد |
|---|---|---|
| مخزون `HB-SSD-7101` في Riyadh Center (من القاعدة) | 0 | **6** |
| `find_branches_with_product("HB-SSD-7101")` عبر الـMCP | Dammam 15، Jeddah 4 | Dammam 15، **Riyadh 6**، Jeddah 4 |
| العميل يسأل في http://localhost:8080: "أي فرع فيه SSD 1TB؟" | | "Dammam Waterfront: 15 وحدة، **Riyadh Center: 6 وحدات**، Jeddah Corniche: 4 وحدات" (107 ثانية، أداتان) |

1. الموظف `riyadh_user` أضاف 6 وحدات من صفحة الإضافة في الـBackoffice ([bo-04](screenshots/bo-04-stock-added.jpg)).
2. بعدها مباشرة، العميل سأل من صفحة العميل بدون أي إعادة تشغيل.
3. الرد عكس الكمية الجديدة ([e2e-stock-added-then-ai-answer](screenshots/e2e-stock-added-then-ai-answer.jpg)).

هذا يثبت إن الخدمات كلها متصلة ببعض على نفس البيانات:
- الـBackoffice يكتب في PostgreSQL.
- الـMCP يقرأ من نفس القاعدة بحساب القراءة فقط.
- الـAI يقرأ عبر الـMCP.
- الصفحة تعرض الرد.

تأكيد من القاعدة بعد السيناريو:

```text
       name        | product_sku | quantity
-------------------+-------------+----------
 Dammam Waterfront | HB-SSD-7101 |       15
 Jeddah Corniche   | HB-SSD-7101 |        4
 Riyadh Center     | HB-SSD-7101 |        6
```

## 4. التجربة من الصفر

الهدف كان نتأكد إن المصحح يقدر يشغّل المشروع من الـREADME وحده. اتبعنا الـREADME حرفياً على نسخة نظيفة من المشروع:
- **مكان النسخة:** `D:\dev\hbntory-fresh`.
- **وش انشال منها:** بدون `.env`، وبدون أي `.venv`، وبدون كاش.
- **اسم مشروع مختلف** (`-p hbntoryfresh`)، عشان ما نلمس الـvolume الحقيقي `hbntory_pgdata`.
- **البناء بـ`--no-cache`:** عشان نتأكد إن الـDockerfiles تبني من الصفر.

| الخطوة في الـREADME | ما حصل |
|---|---|
| 1. `Copy-Item .env.example .env` | بالقيم التجريبية كما هي ✅ |
| 3. `docker compose up -d --build` | البناء من الصفر والتشغيل خلال **54 ثانية** ✅ |
| `docker compose ps` | **الخدمات الست `healthy`** بعد حوالي 30 ثانية ✅ |
| تجهيز القاعدة تلقائياً | سجل الـbackoffice: الـmigrations `0001` و`0002` انطبقت، والـseed أنشأ 3 فروع، وأدمن، و3 موظفين، و11 سطر مخزون ✅ |
| دخول الأدمن بـ`ADMIN_PASSWORD` من `.env` | تحويل إلى `/admin/`. و`/admin/users` رجع 200، و`/stock/` رجع **403** ✅ |
| دخول `riyadh_user` بـ`DEMO_USER_PASSWORD` | تحويل إلى `/stock/`، والصفحة فيها اسم الفرع وأسماء المنتجات من الـAPI. و`/admin/users` رجع **403** ✅ |
| كلمة مرور غلط | 401 مع رسالة الخطأ العامة ✅ |
| زائر يفتح `/stock/` | تحويل إلى `/login?next=/stock/` ✅ |
| الـMCP بحساب القراءة فقط | `get_stock_by_branch("Riyadh Center")` رجع 4 منتجات بكمياتها ✅ |
| 4. `ollama serve`، و5. `health?deep=true` | `"llm":"ok"` و`"mcp":"ok (7 tools)"` ✅ |
| سؤال للـAI | "أي فرع فيه HB-MON-2101؟" رجع Jeddah Corniche 7 وRiyadh Center 4، وهذي بيانات الـseed الجديد بالضبط. والـheader فيه `access-control-allow-origin: http://localhost:8080` ✅ |
| صفحة العميل وProduct API | `http://localhost:8080` رجع 200، والـAPI رجع 40 منتج و5 موردين ✅ |

**بعد التجربة:**
- حذفنا المشروع المؤقت وحده بـ`docker compose -p hbntoryfresh down -v`، وهذا حذف `hbntoryfresh_pgdata` فقط، وحذفنا مجلد النسخة.
- رجّعنا المشروع الأساسي، وبياناته باقية كما هي: 3 فروع، و5 مستخدمين، و12 سطر مخزون، ومخزون Riyadh من SSD = 6. والـseed طبع `seed skipped`.

**وش صلحنا في الـREADME بعد التجربة:**
- **بعد تثبيت Ollama:** لازم نافذة PowerShell جديدة، عشان الأمر `ollama` يظهر.
- **تطبيق الشريط:** المثبّت يشغّل تطبيق Ollama في شريط المهام، وهذا ياخذ المنفذ 11434 فيفشل `ollama serve`. أضفنا خطوة إغلاقه، وسطر في حل المشاكل.
- **أسطر جديدة في "حل المشاكل":** "خدمة الذكاء الاصطناعي غير متاحة"، و`backoffice` غير healthy.
- **التوثيق القديم:** كان يطلب تشغيل الـbackoffice بـ`flask run` وتجهيز القاعدة يدوياً. الحين الطريقة الأساسية Docker، والـmigrations والـseed تلقائية.

## 5. لقطات الشاشة

<a id="لقطات-الشاشة"></a>

**الـBackoffice:**

| اللقطة | ماذا تبيّن |
|---|---|
| [bo-01-login.jpg](screenshots/bo-01-login.jpg) | صفحة تسجيل الدخول |
| [bo-02-employee-stock.jpg](screenshots/bo-02-employee-stock.jpg) | مخزون موظف فرع Riyadh Center، والأسماء والأسعار من الـAPI |
| [bo-03-add-form.jpg](screenshots/bo-03-add-form.jpg) | فورم الإضافة: البحث `ssd` واختيار المنتج من الكتالوج |
| [bo-04-stock-added.jpg](screenshots/bo-04-stock-added.jpg) | رسالة نجاح الإضافة والكمية الجديدة في الجدول |
| [bo-05-withdraw-refused.jpg](screenshots/bo-05-withdraw-refused.jpg) | رفض السحب أكثر من المتوفر |
| [bo-06-admin-users.jpg](screenshots/bo-06-admin-users.jpg) | قائمة المستخدمين عند الأدمن، مع المحذوفين |
| [bo-07-admin-403-on-stock.jpg](screenshots/bo-07-admin-403-on-stock.jpg) | الأدمن ياخذ 403 على صفحة المخزون |

**صفحة العميل:**

| اللقطة | ماذا تبيّن |
|---|---|
| [e2e-stock-added-then-ai-answer.jpg](screenshots/e2e-stock-added-then-ai-answer.jpg) | ⭐ رد العميل بعد إضافة الموظف (Riyadh Center: 6) |
| [01-example-filled.jpg](screenshots/01-example-filled.jpg) | زر مثال يعبّي الخانة |
| [02-waiting.jpg](screenshots/02-waiting.jpg) | الانتظار: مؤشر وعدّاد وزر إلغاء |
| [03-waiting-30s-message.jpg](screenshots/03-waiting-30s-message.jpg) | رسالة الانتظار بعد 30 ثانية |
| [04-product-details.jpg](screenshots/04-product-details.jpg) | تفاصيل منتج (أُعيد أخذها في Task 7) |
| [05-which-branch.jpg](screenshots/05-which-branch.jpg) | أي فرع فيه منتج (أُعيد أخذها في Task 7) |
| [06-branch-products.jpg](screenshots/06-branch-products.jpg) | منتجات فرع (أُعيد أخذها في Task 7) |
| [07-shopping-list.jpg](screenshots/07-shopping-list.jpg) | قائمة مشتريات (أُعيد أخذها في Task 7) |
| [08-not-found-and-out-of-scope.jpg](screenshots/08-not-found-and-out-of-scope.jpg) | منتج غير موجود، وسؤال خارج النطاق (أُعيد أخذها في Task 7) |
| [09-cancelled.jpg](screenshots/09-cancelled.jpg) | زر الإلغاء أثناء الانتظار |
| [10-llm-unavailable.jpg](screenshots/10-llm-unavailable.jpg) | Ollama متوقف: "خدمة الذكاء الاصطناعي غير متاحة حالياً" |
| [11-data-unavailable.jpg](screenshots/11-data-unavailable.jpg) | بيانات المتجر غير متاحة |
| [12-service-unreachable.jpg](screenshots/12-service-unreachable.jpg) | الـAI service متوقف |
| [13-out-of-scope-bidi-fixed.jpg](screenshots/13-out-of-scope-bidi-fixed.jpg) | الرد خارج النطاق بعد إصلاح اتجاه النص الإنجليزي |
| [14-running-low.jpg](screenshots/14-running-low.jpg) | زر "قرب يخلص": المنتجات اللي قربت تخلص في فرع Riyadh Center، من أداة `get_low_stock` |
