from flask_wtf import FlaskForm
from wtforms import PasswordField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, EqualTo, Length, Regexp

USERNAME_HELP = "من 3 إلى 64 حرفاً: حروف إنجليزية أو أرقام أو . _ -"
PASSWORD_MIN = "كلمة المرور يجب أن تكون 8 أحرف على الأقل."
PASSWORD_MISMATCH = "كلمتا المرور غير متطابقتين."


def _username_field():
    return StringField(
        "اسم المستخدم",
        validators=[
            DataRequired("اسم المستخدم مطلوب."),
            Regexp(r"^[A-Za-z0-9_.\-]{3,64}$", message=USERNAME_HELP),
        ],
    )


def _branch_field():
    return SelectField("الفرع", coerce=int, validators=[DataRequired("الفرع مطلوب.")],
                       validate_choice=True)


class _ArabicChoiceMixin:
    """WTForms' "Not a valid choice" / integer messages are English: show an Arabic one."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        branch = getattr(self, "branch_id", None)
        if branch is not None:
            branch.gettext = lambda s: "اختر فرعاً من القائمة."  # type: ignore[attr-defined]


class _PasswordFields:
    password = PasswordField("كلمة المرور", validators=[DataRequired(PASSWORD_MIN), Length(min=8, max=256, message=PASSWORD_MIN)])
    confirm = PasswordField("تأكيد كلمة المرور", validators=[DataRequired(PASSWORD_MISMATCH), EqualTo("password", message=PASSWORD_MISMATCH)])


class CreateUserForm(_ArabicChoiceMixin, _PasswordFields, FlaskForm):
    """Creates a branch user only: there is no role field, so no second admin can be made."""

    username = _username_field()
    branch_id = _branch_field()
    submit = SubmitField("إنشاء المستخدم")


class EditUserForm(_ArabicChoiceMixin, FlaskForm):
    """No role field. For the admin account the view removes branch_id (admin has no branch)."""

    username = _username_field()
    branch_id = _branch_field()
    submit = SubmitField("حفظ")


class PasswordForm(_PasswordFields, FlaskForm):
    submit = SubmitField("تغيير كلمة المرور")


class ConfirmForm(FlaskForm):
    """Only carries the CSRF token (delete / restore confirmations)."""

    submit = SubmitField("تأكيد")
