"""Service-level failures, each mapped to an HTTP status and a customer-facing message."""

from __future__ import annotations


class ServiceFailure(Exception):
    code = "internal_error"
    status = 500
    message_ar = "حدث خطأ غير متوقع. حاول مرة أخرى."
    message_en = "Something went wrong. Please try again."

    def __init__(self, detail: str = ""):
        super().__init__(detail or self.code)
        self.detail = detail  # logged only, never sent to the customer


class LlmUnavailable(ServiceFailure):
    code = "llm_unavailable"
    status = 503
    message_ar = "نموذج الذكاء الاصطناعي غير متاح حالياً. حاول بعد قليل."
    message_en = "The AI model is not available right now. Please try again shortly."


class LlmTimeout(ServiceFailure):
    code = "llm_timeout"
    status = 504
    message_ar = "استغرق تجهيز الإجابة وقتاً أطول من المسموح. حاول مرة أخرى بسؤال أبسط."
    message_en = "Preparing the answer took too long. Please try again with a simpler question."


class McpUnavailable(ServiceFailure):
    code = "data_unavailable"
    status = 503
    message_ar = "خدمة بيانات المنتجات والمخزون غير متاحة حالياً. حاول بعد قليل."
    message_en = "The product and stock data service is not available right now. Please try again shortly."


class LlmRateLimited(ServiceFailure):
    """The cloud model's free tier refused the request (HTTP 429: too many requests or tokens)."""

    code = "llm_rate_limited"
    status = 429
    message_ar = "خدمة الذكاء الاصطناعي مشغولة الآن (وصلنا لحد الأسئلة المسموح به مؤقتاً). حاول مرة أخرى بعد دقيقة."
    message_en = "The AI service is busy right now (the temporary request limit was reached). Please try again in a minute."
