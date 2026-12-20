from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField, SubmitField
from wtforms.validators import DataRequired, Length


class LoginForm(FlaskForm):
    username = StringField("اسم المستخدم", validators=[DataRequired(), Length(max=64)])
    password = PasswordField("كلمة المرور", validators=[DataRequired(), Length(max=256)])
    submit = SubmitField("تسجيل الدخول")


class LogoutForm(FlaskForm):
    """Empty form: only carries the CSRF token, so logout is a protected POST."""

    submit = SubmitField("تسجيل الخروج")
