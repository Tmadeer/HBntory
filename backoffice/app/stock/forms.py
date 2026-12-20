"""Stock forms. None of them has a branch field: the branch always comes from the session."""

from flask_wtf import FlaskForm
from wtforms import IntegerField, StringField, SubmitField
from wtforms.validators import DataRequired, InputRequired, Length, NumberRange

QUANTITY_MESSAGE = "الكمية يجب أن تكون عدداً صحيحاً أكبر من صفر."


class StockChangeForm(FlaskForm):
    # The template renders `sku` as a <select> (catalog products / products in the branch);
    # the service re-checks everything, so a hand-crafted value gains nothing.
    sku = StringField("المنتج", validators=[DataRequired("اختر منتجاً."), Length(max=64)])
    quantity = IntegerField(
        "الكمية",
        validators=[InputRequired(QUANTITY_MESSAGE), NumberRange(min=1, message=QUANTITY_MESSAGE)],
    )
    submit = SubmitField("تنفيذ")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # IntegerField's own message for "abc" / "1.5" is in English: replace it.
        self.quantity.gettext = lambda s: QUANTITY_MESSAGE  # type: ignore[attr-defined]


class AddStockForm(StockChangeForm):
    submit = SubmitField("إضافة")


class WithdrawStockForm(StockChangeForm):
    submit = SubmitField("سحب")
