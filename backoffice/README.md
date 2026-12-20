# HBntory Backoffice

تطبيق الموظفين (Flask). يحتوي: قاعدة البيانات والـmodels والـmigrations والـseed وقواعد المخزون (Task 1)، وتسجيل الدخول والـsessions والـCSRF والصلاحيات (Task 2)، وصفحات المخزون لموظف الفرع وإدارة المستخدمين للأدمن (Task 3). الصفحات وصلاحياتها في [docs/BACKOFFICE.md](../docs/BACKOFFICE.md).

التوثيق: [docs/BACKOFFICE.md](../docs/BACKOFFICE.md)، [docs/DATABASE.md](../docs/DATABASE.md)، [docs/AUTH.md](../docs/AUTH.md)، [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md)، [docs/DECISIONS.md](../docs/DECISIONS.md). تشغيل Docker في [README.md](../README.md#خطوات-التجهيز-من-الصفر) الرئيسي.

## المتطلبات

- Python 3.12 أو أحدث
- Docker Desktop، لتشغيل PostgreSQL والـProduct API (`docker compose up -d` من جذر المشروع)
- مسار قصير للمشروع (مثل `D:\dev\hbntory`). المسارات الطويلة على Windows تُفشل `pip install` و`git` بخطأ `filename too long`.

## 1. الـvenv (مرة واحدة)

كل الأوامر من داخل مجلد `backoffice/` في PowerShell:

```powershell
cd D:\dev\hbntory\backoffice
```

```powershell
python -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

## 2. تفعيل الـvenv (في كل نافذة PowerShell جديدة، قبل أي أمر `flask` أو `pytest`)

```powershell
.\.venv\Scripts\Activate.ps1
```

**كيف تعرف أنه مفعّل:** يظهر `(.venv)` في بداية سطر الأوامر، وهذا الأمر يطبع مساراً ينتهي بـ`backoffice\.venv\Scripts\python.exe`:

```powershell
(Get-Command python).Source
```

**إذا ظهر خطأ `running scripts is disabled on this system`:** سياسة PowerShell تمنع السكربتات. اسمح بها لهذه النافذة فقط (لا يغيّر شيئاً دائماً):

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

ثم أعد أمر التفعيل. للسماح الدائم لحسابك فقط: `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`.

**للإلغاء:** `deactivate`.

**بدون تفعيل:** أي أمر يعمل أيضاً إذا كتبت مسار Python كاملاً، مثل `.\.venv\Scripts\python.exe -m flask --app wsgi seed` و`.\.venv\Scripts\python.exe -m pytest`.

## 3. ملف `backoffice/.env`

```powershell
Copy-Item .env.example .env
```

افتح `backoffice\.env` وعدّل:

| المتغير | القيمة |
|---|---|
| `SECRET_KEY` | قيمة عشوائية: `python -c "import secrets; print(secrets.token_hex(32))"` |
| `DATABASE_URL` | للعمل على PostgreSQL في Docker: `postgresql+psycopg://hbntory_app:<POSTGRES_PASSWORD>@localhost:5432/hbntory`، و`<POSTGRES_PASSWORD>` نفس القيمة في `.env` الرئيسي (جذر المشروع). بدون Docker: اتركها `sqlite:///hbntory_dev.db` |
| `DB_READONLY_USER` | نفس القيمة في `.env` الرئيسي (`hbntory_readonly`) |
| `ADMIN_USERNAME` | اسم دخول الـadmin (الافتراضي `admin`) |
| `ADMIN_PASSWORD` | **كلمة مرورك** للـadmin، 8 أحرف على الأقل |
| `DEMO_USER_PASSWORD` | **كلمة مرورك** للمستخدمين التجريبيين الثلاثة، 8 أحرف على الأقل |

الملف مضاف إلى `.gitignore`، وكلمات المرور تُخزَّن في قاعدة البيانات hashed (scrypt) فقط.

## 4. إنشاء الجداول وتشغيل الـseed

بعد تفعيل الـvenv، وبعد ما يكون `docker compose ps` يعرض الخدمتين `healthy`:

```powershell
flask --app wsgi db upgrade
```

```powershell
flask --app wsgi seed
```

النتيجة المتوقعة في أول مرة:

```text
branches  created:  3   already present:  0
admin     created:  1   already present:  0
users     created:  3   already present:  0
stock     created: 11   already present:  0
```

ثم تسجّل الدخول (من Task 2) بـ`admin` و`ADMIN_PASSWORD`، أو بـ`riyadh_user` / `jeddah_user` / `dammam_user` و`DEMO_USER_PASSWORD`.

**ملاحظات:**

- الـseed يمكن تشغيله أكثر من مرة: لا يكرر شيئاً، و**لا يغيّر كلمة مرور مستخدم موجود**. إذا أردت كلمات مرور جديدة لمستخدمين موجودين، ابدأ بجداول فاضية:

  ```powershell
  flask --app wsgi db downgrade base
  ```

  ```powershell
  flask --app wsgi db upgrade
  ```

  ثم `flask --app wsgi seed` من جديد. هذا يحذف كل بيانات الـbackoffice في قاعدة البيانات.

- لتمرير كلمات المرور لمرة واحدة بدل ملف `.env` (تبقى في نافذة PowerShell الحالية فقط):

  ```powershell
  $env:ADMIN_PASSWORD = Read-Host "Admin password"
  ```

  ```powershell
  $env:DEMO_USER_PASSWORD = Read-Host "Demo users password"
  ```

  ثم `flask --app wsgi seed`. متغيرات البيئة تتقدم على قيم `.env`.

- للتأكد أن SKUs الخاصة بالـseed موجودة في الكتالوج وغير discontinued (يحتاج الـProduct API):

  ```powershell
  flask --app wsgi check-seed-skus
  ```

## 5. تشغيل الـBackoffice

### الطريقة الأساسية: Docker (مع باقي الخدمات)

من جذر المشروع:

```powershell
docker compose up -d --build
```

خدمة `backoffice` تبني الصورة من `backoffice/Dockerfile` وتشتغل بـ**gunicorn** على المنفذ 8000. عند كل تشغيل، السكربت `docker-entrypoint.sh`:

1. يطبّق الـmigrations: `flask --app wsgi db upgrade`.
2. يشغّل الـseed **إذا كانت القاعدة فاضية فقط**: `flask --app wsgi seed --if-empty`. إذا فيها فروع أو مستخدمين يطبع `seed skipped` ولا يلمس شيئاً.
3. يشغّل gunicorn.

الإعدادات تجي من `.env` **الرئيسي** (جذر المشروع): `BACKOFFICE_SECRET_KEY` و`ADMIN_USERNAME` و`ADMIN_PASSWORD` و`DEMO_USER_PASSWORD`. وداخل Docker يكون `PRODUCT_API_URL=http://external-products-api:5000`.

```powershell
docker compose logs -f backoffice
```

ثم افتح http://localhost:8000. ستُحوَّل إلى صفحة تسجيل الدخول.

### للتطوير فقط: تشغيل محلي بـFlask

إذا تبين تعديل الكود وتشوفين التغيير فوراً، أوقفي حاوية الـbackoffice أولاً (لأن المنفذ 8000 واحد):

```powershell
docker compose stop backoffice
```

ثم بعد تفعيل الـvenv، ومن داخل `backoffice/` (يقرأ `backoffice\.env`):

```powershell
flask --app wsgi run --port 8000 --debug
```

ارجعي لـDocker بعدها بـ`docker compose start backoffice`.

| الحساب | اسم المستخدم | كلمة المرور | يفتح على |
|---|---|---|---|
| الأدمن | قيمة `ADMIN_USERNAME` (الافتراضي `admin`) | قيمة `ADMIN_PASSWORD` في `.env` الرئيسي (أو `backoffice\.env` للتشغيل المحلي) | `/admin/` |
| فرع Riyadh Center | `riyadh_user` | قيمة `DEMO_USER_PASSWORD` | `/stock/` |
| فرع Jeddah Corniche | `jeddah_user` | قيمة `DEMO_USER_PASSWORD` | `/stock/` |
| فرع Dammam Waterfront | `dammam_user` | قيمة `DEMO_USER_PASSWORD` | `/stock/` |

- `--debug` للتطوير فقط: يعيد التحميل عند تعديل الكود ويعرض الأخطاء بالتفصيل. لا تستخدمه على خادم مشترك (الـDocker يستخدم gunicorn بدونه).
- الصلاحيات وطريقة عملها في [docs/AUTH.md](../docs/AUTH.md).

## 6. الاختبارات

بعد تفعيل الـvenv:

| النوع | الأمر | يحتاج |
|---|---|---|
| unit فقط (سريعة، SQLite في الذاكرة وAPI وهمي) | `pytest -m "not integration"` | لا شيء |
| integration فقط (PostgreSQL والـProduct API الحقيقيان) | `pytest -m integration` | `docker compose up -d`، ومنفذ قاعدة البيانات مفتوح بملف (`docker-compose.dbport.yml`)، و`.env` الرئيسي |
| الكل | `pytest` | |

- **منفذ قاعدة البيانات (ADR-017):** غير منشور افتراضياً. افتحه قبل اختبارات الـintegration، وسكّره بعدها:

  ```powershell
  docker compose -f docker-compose.yml -f docker-compose.dbport.yml up -d db
  ```

  ```powershell
  docker compose up -d db
  ```

- اختبارات الـintegration **تتخطى نفسها تلقائياً** (`SKIPPED ... run docker compose up -d`) إذا كان Docker متوقفاً أو الخدمات غير متاحة.
- **لا تلمس قاعدة بيانات التطوير:** تنشئ قاعدة مؤقتة `hbntory_test`، وتبني فيها الجداول بالـmigrations الحقيقية، ثم تحذفها في النهاية.
- تقرأ الإعدادات من `.env` الرئيسي (جذر المشروع)، ومتغيرات البيئة تتقدم عليها. يمكن تغيير العناوين بـ`DB_HOST` و`DB_HOST_PORT` و`INTEGRATION_PRODUCT_API_URL`.

| الملف | ما يختبره |
|---|---|
| `tests/test_stock_service.py` | قواعد المخزون: السالب، الصفر، العدد غير الصحيح، فرع غير موجود، منتج غير موجود (404)، منتج discontinued، توقف الـAPI (503، timeout، رفض الاتصال)، السحب أكثر من المتاح، صلاحيات الـadmin والمستخدم المحذوف |
| `tests/test_auth.py` | تسجيل الدخول الصحيح والخطأ، المستخدم المحذوف (قبل وأثناء الـsession)، الزائر، 403 للمستخدم في صفحات الأدمن وللأدمن في المخزون، محاولة تعديل مخزون فرع آخر، الطلبات بدون CSRF token، خصائص الـcookie، الـopen redirect، وأن كل route محمي |
| `tests/test_stock_pages.py` | صفحات موظف الفرع: العرض (طلب واحد للكتالوج)، الاستعلام بالـSKU والاسم، الإضافة والسحب بالحالات الصحيحة والغلط، فرع آخر، والـAPI متوقف (503 وtimeout ورفض الاتصال) |
| `tests/test_admin_pages.py` | صفحات الأدمن: القائمة والفلتر، الإنشاء والتحقق، التعديل، كلمة المرور وإنهاء الجلسات، الحذف الناعم (المخزون باقٍ والدخول مرفوض)، الاسترجاع، حذف النفس، منع أدمن ثانٍ، 403 للموظف، صفحتا 404 و500 |
| `tests/test_user_service.py` | قواعد `UserService` بدون HTTP |
| `tests/test_db_constraints.py` | قيود الـDB على SQLite |
| `tests/test_products_client.py` | الـ404 والـ503 وإعادة المحاولة، والـJSON غير الصالح، والقائمة الفاضية، والـpagination، وكشف discontinued |
| `tests/test_seed.py` | الـidempotency، وكلمات المرور hashed ومن الـenv، وسيناريو "أي فرع فيه X و Y و Z" |
| `tests/integration/test_postgres_constraints.py` | على PostgreSQL: الكمية السالبة، تكرار المنتج في نفس الفرع، مستخدم عادي بدون فرع، admin ثانٍ |
| `tests/integration/test_product_api_live.py` | على الـAPI الحقيقي: 404، و503 بـ`force_error=true`، و`HB-OLD-1301` discontinued، والبطء والـtimeout، والـpagination، وقواعد الـservice |
| `tests/integration/test_readonly_role.py` | حساب القراءة فقط: يقرأ `branches` و`stock`، ويُرفض على `users` وعلى INSERT وUPDATE وDELETE وCREATE |

## الهيكل

```text
backoffice/
├── app/
│   ├── __init__.py            # create_app
│   ├── config.py              # الإعدادات من environment variables
│   ├── extensions.py          # db, migrate, naming convention, SQLite foreign keys
│   ├── models.py              # Branch, User, Stock
│   ├── security.py            # hash_password / verify_password (scrypt)
│   ├── seed.py                # البيانات الأولية (idempotent)
│   ├── cli.py                 # flask seed, flask check-seed-skus
│   ├── main.py                # / وحماية كل الصفحات وترويسات الأمان
│   ├── auth/                  # login, logout, decorators (admin_required, user_required)
│   ├── admin/                 # إدارة المستخدمين (views + forms)
│   ├── stock/                 # مخزون الفرع: عرض، استعلام، إضافة، سحب
│   ├── templates/             # Jinja2
│   ├── static/style.css
│   └── services/
│       ├── errors.py          # أخطاء الـdomain بأكواد ثابتة
│       ├── products_client.py # client للـProduct API
│       └── stock_service.py   # قواعد المخزون
├── migrations/versions/       # 0001_initial.py, 0002_readonly_grants.py
├── tests/
│   └── integration/           # PostgreSQL + Product API الحقيقيان
├── .venv/                     # لا يُرفع إلى git
├── wsgi.py
├── requirements.txt
├── requirements-dev.txt
└── .env.example
```
