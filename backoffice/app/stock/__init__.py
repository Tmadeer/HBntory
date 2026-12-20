"""Branch-user area: stock of the user's own branch (docs/BACKOFFICE.md).

The branch is always current_user.branch_id (StockService.*_for_user). No route, form field
or query parameter can name another branch.
Product details come from the catalog (one Product API request per page); if the API is down
or slow, pages still show SKU + quantity and withdrawals still work.
"""

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user

from ..auth.decorators import user_required
from ..services import get_catalog, get_stock_service
from ..services.errors import ServiceError
from ..services.messages import message_for
from .forms import AddStockForm, WithdrawStockForm

bp = Blueprint("stock", __name__, url_prefix="/stock")

MAX_QUERY_LENGTH = 64


def _rows_with_details(rows, catalog):
    return [{"stock": row, "product": catalog.get(row.product_sku)} for row in rows]


def _form_error_messages(form) -> list[str]:
    return [message for errors in form.errors.values() for message in errors if isinstance(message, str)]


@bp.get("/")
@user_required
def dashboard():
    rows = get_stock_service().list_stock_for_user(current_user)
    in_stock = [row for row in rows if row.quantity > 0]
    catalog = get_catalog()
    return render_template(
        "stock/dashboard.html",
        items=_rows_with_details(in_stock, catalog),
        out_of_stock=len(rows) - len(in_stock),
        catalog=catalog,
    )


@bp.get("/query")
@user_required
def query():
    q = (request.args.get("q") or "").strip()[:MAX_QUERY_LENGTH]
    quantities = {row.product_sku: row.quantity for row in get_stock_service().list_stock_for_user(current_user)}
    catalog = get_catalog() if q else None
    results = []
    if q and catalog.available:
        matches = {p["sku"].upper(): p for p in catalog.search(q)}
        # SKUs in the branch that the catalog no longer lists are still searchable by SKU.
        for sku in quantities:
            if q.lower() in sku.lower() and sku not in matches:
                matches[sku] = None
        results = [
            {"sku": sku, "product": product, "quantity": quantities.get(sku, 0)}
            for sku, product in matches.items()
        ]
    elif q:
        results = [
            {"sku": sku, "product": None, "quantity": qty}
            for sku, qty in sorted(quantities.items())
            if q.lower() in sku.lower()
        ]
    return render_template("stock/query.html", q=q, results=results, catalog=catalog)


@bp.route("/add", methods=["GET", "POST"])
@user_required
def add():
    form = AddStockForm()
    if form.validate_on_submit():
        try:
            row = get_stock_service().add_stock_for_user(current_user, form.sku.data, form.quantity.data)
        except ServiceError as exc:
            flash(message_for(exc), "error")
            return redirect(url_for("stock.add", q=request.args.get("q") or None))
        flash(f"تمت إضافة {form.quantity.data} من {row.product_sku}. الكمية الحالية في فرعك: {row.quantity}.", "success")
        return redirect(url_for("stock.dashboard"))

    status = 200
    if form.is_submitted():
        for message in _form_error_messages(form):
            flash(message, "error")
        status = 400

    q = (request.args.get("q") or "").strip()[:MAX_QUERY_LENGTH]
    catalog = get_catalog()
    products = catalog.search(q, include_discontinued=False) if q else catalog.active_products()
    return render_template("stock/add.html", form=form, catalog=catalog, products=products, q=q), status


@bp.route("/withdraw", methods=["GET", "POST"])
@user_required
def withdraw():
    form = WithdrawStockForm()
    service = get_stock_service()
    if form.validate_on_submit():
        try:
            row = service.withdraw_stock_for_user(current_user, form.sku.data, form.quantity.data)
        except ServiceError as exc:
            flash(message_for(exc), "error")
            return redirect(url_for("stock.withdraw"))
        flash(f"تم سحب {form.quantity.data} من {row.product_sku}. الكمية المتبقية في فرعك: {row.quantity}.", "success")
        return redirect(url_for("stock.dashboard"))

    status = 200
    if form.is_submitted():
        for message in _form_error_messages(form):
            flash(message, "error")
        status = 400

    rows = [row for row in service.list_stock_for_user(current_user) if row.quantity > 0]
    catalog = get_catalog()
    return render_template(
        "stock/withdraw.html", form=form, items=_rows_with_details(rows, catalog), catalog=catalog
    ), status
