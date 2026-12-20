"""Arabic user-facing messages for every service error code (one place for the whole UI)."""

from .errors import ServiceError

ERROR_MESSAGES = {
    # stock
    "INVALID_QUANTITY": "الكمية يجب أن تكون عدداً صحيحاً أكبر من صفر.",
    "INVALID_SKU": "اختر منتجاً صالحاً.",
    "BRANCH_NOT_FOUND": "الفرع غير موجود.",
    "PRODUCT_NOT_FOUND": "المنتج غير موجود في الكتالوج.",
    "PRODUCT_DISCONTINUED": "هذا المنتج متوقف (discontinued): لا يمكن إضافة مخزون له، ويمكن السحب منه فقط.",
    "PRODUCT_API_UNAVAILABLE": "كتالوج المنتجات غير متاح حالياً (متوقف أو بطيء)، فلا يمكن إضافة مخزون الآن. حاول بعد قليل.",
    "PRODUCT_API_ERROR": "رد غير متوقع من كتالوج المنتجات. حاول بعد قليل.",
    "STOCK_NOT_FOUND": "لا يوجد مخزون لهذا المنتج في فرعك.",
    "INSUFFICIENT_STOCK": "الكمية المتوفرة في فرعك غير كافية.",
    "FORBIDDEN": "غير مسموح.",
    # users
    "USER_NOT_FOUND": "المستخدم غير موجود.",
    "INVALID_USERNAME": "اسم المستخدم يجب أن يكون من 3 إلى 64 حرفاً: حروف إنجليزية أو أرقام أو . _ -",
    "USERNAME_TAKEN": "اسم المستخدم مستخدم من قبل (حتى المستخدمون المحذوفون يحتفظون بأسمائهم).",
    "INVALID_PASSWORD": "كلمة المرور يجب أن تكون 8 أحرف على الأقل.",
    "ADMIN_PROTECTED": "لا يمكن حذف حساب الأدمن، ولا إعطاؤه فرعاً، ولا إنشاء أدمن ثانٍ.",
    "USER_DELETED": "هذا المستخدم محذوف. استرجعه أولاً.",
    "USER_NOT_DELETED": "هذا المستخدم غير محذوف.",
}

API_DOWN_BANNER = "تفاصيل المنتجات (الاسم والتصنيف والسعر) غير متوفرة مؤقتاً لأن كتالوج المنتجات لا يستجيب. الكميات المعروضة صحيحة، والسحب يعمل، والإضافة متوقفة حتى يعود الكتالوج."


def message_for(error: ServiceError) -> str:
    if error.code == "INSUFFICIENT_STOCK":
        return f"الكمية المتوفرة في فرعك غير كافية: المتوفر {error.available}، والمطلوب {error.requested}."
    return ERROR_MESSAGES.get(error.code, error.message)
