# HBntory: قاعدة البيانات (Task 1)

> الكود: `backoffice/app/models.py`، والـmigration: `backoffice/migrations/versions/0001_initial.py`، وقواعد المخزون: `backoffice/app/services/stock_service.py`.
> القرارات المرتبطة في [DECISIONS.md](DECISIONS.md): ADR-005 (PostgreSQL)، ADR-006 (scrypt)، ADR-007 و ADR-013 (الـProduct API)، ADR-010 (الصلاحيات)، ADR-012 (التزامن)، ADR-014 (مكان التحقق).

## 1. الجداول

ثلاثة جداول فقط، وهي ما تحتاجه المتطلبات. لا يوجد جدول للمنتجات، ولا جدول لحركات المخزون (مؤجَّل في [MVP.md](MVP.md)).

### `branches`

| العمود | النوع | القيود | الوصف |
|---|---|---|---|
| `id` | `INTEGER` | `PRIMARY KEY` | |
| `name` | `VARCHAR(100)` | `NOT NULL`, `UNIQUE`, `CHECK (length(trim(name)) > 0)` | اسم الفرع |
| `location` | `VARCHAR(200)` | nullable | المدينة أو العنوان |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default now | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, default now، يتحدث مع كل تعديل | |

### `users`

| العمود | النوع | القيود | الوصف |
|---|---|---|---|
| `id` | `INTEGER` | `PRIMARY KEY` | |
| `username` | `VARCHAR(64)` | `NOT NULL`, `UNIQUE`, `CHECK (length(trim(username)) > 0)` | يبقى محجوزاً بعد الـsoft-delete |
| `password_hash` | `VARCHAR(255)` | `NOT NULL` | hash بـscrypt (Werkzeug)، ولا تُخزَّن كلمة المرور أبداً |
| `role` | `VARCHAR(16)` | `NOT NULL`, `CHECK (role IN ('admin','user'))` | |
| `branch_id` | `INTEGER` | `FK → branches.id ON DELETE RESTRICT`, nullable, indexed | `NULL` للـadmin فقط |
| `deleted_at` | `TIMESTAMPTZ` | nullable | الـsoft-delete: `NULL` يعني الحساب نشط |
| `created_at`, `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

قيود إضافية على `users`:

- `ck_users_role_branch_consistent`: `(role = 'admin' AND branch_id IS NULL) OR (role = 'user' AND branch_id IS NOT NULL)`. المستخدم العادي يتبع فرعاً واحداً بالضبط، والـadmin بدون فرع.
- `uq_users_single_admin`: partial unique index على `role` حيث `role = 'admin'`. لا يمكن وجود أكثر من admin واحد، حتى لو كان الأول محذوفاً soft-delete.

### `stock`

| العمود | النوع | القيود | الوصف |
|---|---|---|---|
| `id` | `INTEGER` | `PRIMARY KEY` | |
| `branch_id` | `INTEGER` | `NOT NULL`, `FK → branches.id ON DELETE RESTRICT` | |
| `product_sku` | `VARCHAR(64)` | `NOT NULL`, indexed, `CHECK (length(trim(product_sku)) > 0)` | معرّف المنتج في الـProduct API، مثل `HB-LAP-1001`. ليس الـ`id` الرقمي |
| `quantity` | `INTEGER` | `NOT NULL`, default 0, `CHECK (quantity >= 0)` | |
| `created_at`, `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

قيود إضافية على `stock`:

- `uq_stock_branch_id_product_sku`: `UNIQUE (branch_id, product_sku)`. صف واحد لكل منتج في كل فرع.
- لا يوجد foreign key على `product_sku`، لأن المنتج في نظام خارجي.
- **لا توجد أي أعمدة لبيانات المنتج** (الاسم، الوصف، السعر، الصور، الفئة، المورّد). اختبار `test_stock_table_has_no_product_metadata_columns` يتأكد من ذلك.
- الصف الذي وصلت كميته إلى 0 يبقى (لا يُحذف)، ليظهر للفرع أن المنتج نفد.

## 2. العلاقات

- `Branch 1 ──< User`: الفرع فيه عدة مستخدمين، والمستخدم العادي يتبع فرعاً واحداً (`User.branch`، `Branch.users`).
- `Branch 1 ──< Stock`: الفرع فيه عدة صفوف مخزون، كل صف لمنتج واحد (`Stock.branch`، `Branch.stock_items`).
- `ON DELETE RESTRICT` على الـforeign keys: لا يمكن حذف فرع له مستخدمون أو مخزون، حتى لا تضيع البيانات.

```mermaid
erDiagram
    BRANCHES ||--o{ USERS : "employs (role=user only)"
    BRANCHES ||--o{ STOCK : "holds"

    BRANCHES {
        int id PK
        string name UK "NOT NULL, not blank"
        string location "nullable"
        datetime created_at "NOT NULL"
        datetime updated_at "NOT NULL"
    }

    USERS {
        int id PK
        string username UK "NOT NULL, not blank"
        string password_hash "NOT NULL, scrypt"
        string role "admin or user"
        int branch_id FK "NULL only for admin"
        datetime deleted_at "NULL means active"
        datetime created_at "NOT NULL"
        datetime updated_at "NOT NULL"
    }

    STOCK {
        int id PK
        int branch_id FK "NOT NULL"
        string product_sku "NOT NULL, e.g. HB-LAP-1001"
        int quantity "NOT NULL, CHECK quantity >= 0"
        datetime created_at "NOT NULL"
        datetime updated_at "NOT NULL"
    }
```

## 3. أسماء القيود

الـmetadata تستخدم naming convention ثابتة (`backoffice/app/extensions.py`)، فأسماء القيود متطابقة في SQLite وPostgreSQL وفي الـmigrations: `pk_<table>`، `fk_<table>_<column>_<referred>`، `uq_<table>_<column>`، `ck_<table>_<name>`، `ix_<table>_<column>`.

## 4. قواعد التحقق من المخزون

### القواعد

| # | القاعدة | الإضافة | السحب | الخطأ (code) | قيد الـDB المقابل |
|---|---|---|---|---|---|
| 1 | الكمية عدد صحيح (`int`): يُرفض `float` و`str` و`None` و`bool` | ✔ | ✔ | `INVALID_QUANTITY` | نوع العمود `INTEGER` |
| 2 | الكمية أكبر من صفر: يُرفض `0` والسالب | ✔ | ✔ | `INVALID_QUANTITY` | |
| 3 | الفرع موجود | ✔ | ✔ | `BRANCH_NOT_FOUND` | foreign key |
| 4 | الـSKU نص غير فارغ، 64 حرفاً كحد أقصى (يُحوَّل إلى trim + upper-case) | ✔ | ✔ | `INVALID_SKU` | `CHECK` غير فارغ، `VARCHAR(64)` |
| 5 | المنتج موجود في الـProduct API (`GET /api/v1/products/{sku}`، الـ404 يعني غير موجود) | ✔ | ✘ | `PRODUCT_NOT_FOUND` | لا يوجد (نظام خارجي) |
| 6 | المنتج ليس discontinued | ✔ | ✘ (السحب مسموح) | `PRODUCT_DISCONTINUED` | لا يوجد |
| 7 | الـProduct API متاح (503، timeout، رفض الاتصال كلها تعني غير متاح) | ✔ (fail closed) | ✘ | `PRODUCT_API_UNAVAILABLE` | لا يوجد |
| 8 | يوجد صف مخزون للمنتج في الفرع | | ✔ | `STOCK_NOT_FOUND` | |
| 9 | الكمية المتاحة كافية، والنتيجة لا تكون سالبة أبداً | | ✔ | `INSUFFICIENT_STOCK` | `CHECK (quantity >= 0)` |
| 10 | المستخدم user نشط وله فرع، والـadmin والمحذوف ممنوعان (دوال `*_for_user`) | ✔ | ✔ | `FORBIDDEN` | `ck_users_role_branch_consistent` |

ترتيب الفحص في الإضافة: 1 ← 2 ← 3 ← 4 ← 5 ← 6 ← 7. الفحوص المحلية الرخيصة تأتي أولاً، فالطلب غير الصحيح لا يستدعي الـProduct API أبداً (اختبار `fake_api.calls == []`).

### كيف تُنفَّذ بدون race conditions

- **الإضافة:** أمر واحد `INSERT ... ON CONFLICT (branch_id, product_sku) DO UPDATE SET quantity = stock.quantity + excluded.quantity`. يعمل في PostgreSQL وSQLite.
- **السحب:** أمر واحد `UPDATE stock SET quantity = quantity - :n WHERE branch_id = :b AND product_sku = :s AND quantity >= :n`، ثم فحص عدد الصفوف المتأثرة. صفر يعني: إما لا يوجد صف (`STOCK_NOT_FOUND`) أو الكمية غير كافية (`INSUFFICIENT_STOCK`، مع الكمية المتاحة).

### مكان التحقق ولماذا (ADR-014)

**الطبقة الأولى: `StockService`.** كل تغيير على جدول `stock` يمر من هنا فقط، للأسباب التالية:

- القواعد 5 و6 و7 تحتاج استدعاء الـProduct API، والـDB لا تستطيع ذلك.
- يعطي أخطاء بأكواد ثابتة ورسائل مفهومة، بدل `IntegrityError` عام.
- يُختبر بدون HTTP ولا متصفح، والـviews في Task 2 و3 تبقى رفيعة.
- مكان واحد للقواعد، فلا تتكرر في كل view.

**الطبقة الثانية: قيود الـDB.** `CHECK (quantity >= 0)`، و`UNIQUE (branch_id, product_sku)`، والـforeign keys، وقيود الـrole والفرع. هذه تحمي البيانات حتى لو تجاوز كودٌ الـservice: سكربت، أو bug، أو SQL يدوي. اختبارات `tests/test_db_constraints.py` تكتب في الـDB مباشرة وتتأكد أنها ترفض البيانات غير الصحيحة.

### لماذا لا يستدعي السحب الـProduct API (ADR-013)

- الصف موجود، أي أن المنتج تحقق منه عند إضافته.
- المتطلب يسمح بسحب المنتجات الـdiscontinued.
- يستمر عمل الفرع (البيع) حتى لو توقف الـProduct API.

## 5. التعامل مع الـProduct API

`backoffice/app/services/products_client.py`:

| الحالة | السلوك |
|---|---|
| `200` | يرجع المنتج (يدعم الجسم المباشر أو المغلّف بـ`product`/`data`) |
| `404` | `ProductNotFoundError` (`PRODUCT_NOT_FOUND`) |
| `5xx` (مثل `503` مع `force_error=true`) | إعادة محاولة واحدة، ثم `ProductAPIUnavailableError(reason="service_error")` |
| timeout (البطء يصل إلى 3000ms، وحد القراءة 5 ثوانٍ وحد الاتصال ثانيتان) | إعادة محاولة واحدة، ثم `reason="timeout"` |
| رفض الاتصال | إعادة محاولة واحدة، ثم `reason="connection"` |
| status آخر أو JSON غير صالح | `ProductAPIError` (`PRODUCT_API_ERROR`) |
| قائمة فاضية | `[]`، وليست خطأ |

- القائمة: `list_products(limit=100, offset=..., include_discontinued=...)` (الحد الأقصى 100، والافتراضي في الـAPI هو 20)، و`iter_all_products()` يمر على كل الصفحات بالـ`offset`.
- `GET /api/v1/products/{sku}` يرجع المنتجات الـdiscontinued أيضاً، ولهذا تستخدمه الإضافة.
- **كشف discontinued** في دالة واحدة `is_discontinued()`. تقبل: `status == "discontinued"`، أو `discontinued: true`، أو `is_discontinued: true`، أو `is_active: false`.
  > ✅ تحقّقنا مع الـAPI الحقيقي (commit `08497b1`): الحقل هو `discontinued` (boolean)، والمنتج `HB-OLD-1301` قيمته `true`. والقائمة ترجع بالشكل `{"count", "limit", "offset", "results"}`. باقي الصيغ مقبولة احتياطاً فقط.

## 6. البيانات الأولية (seed)

`flask --app wsgi seed` (الكود في `backoffice/app/seed.py`):

- **idempotent:** يبحث عن كل صف بمفتاحه الفريد (اسم الفرع، الـusername، `(branch_id, product_sku)`)، وينشئ الناقص فقط. لا يعيد تعيين كلمات المرور أو الكميات التي عُدّلت.
- **كلمات المرور** من environment variables (`ADMIN_PASSWORD` و`DEMO_USER_PASSWORD`، 8 أحرف على الأقل)، وتُخزَّن hashed. إذا لم تُعرَّف يتوقف الـseed برسالة واضحة.
- **admin واحد** (`ADMIN_USERNAME`، والافتراضي `admin`) بدون فرع.
- **3 فروع** ومستخدم عادي لكل فرع:

| الفرع | المستخدم | HB-LAP-1001 | HB-MON-2101 | HB-KBD-4101 | HB-MSE-4201 | HB-SSD-7101 |
|---|---|---|---|---|---|---|
| Riyadh Center | `riyadh_user` | 5 | 4 | 10 | 1 | |
| Jeddah Corniche | `jeddah_user` | 2 | 7 | 3 | | 4 |
| Dammam Waterfront | `dammam_user` | | | 1 | 8 | 15 |

سيناريوهات للاختبار:

- "أبغى 3 من HB-LAP-1001 و2 من HB-MON-2101 و4 من HB-KBD-4101" ← **Riyadh Center** فقط. Jeddah فيه المنتجات الثلاثة لكن الكمية غير كافية.
- "2 من HB-MSE-4201 و3 من HB-SSD-7101" ← **Dammam Waterfront** فقط.
- "أي فرع فيه HB-KBD-4101؟" ← الفروع الثلاثة.
