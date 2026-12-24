from datetime import date

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_login import login_required, current_user

from app import db
from app.models.expense import CATEGORY_NAMES, EXPENSE_CATEGORIES, Expense
from app.services.entries import is_double_click, remember_deleted, suggest_category
from app.services.forms import FormError, money, read_amount, read_choice, read_date, read_text, today
from app.services.money import get_monthly_summary, month_range

expense_bp = Blueprint('expense', __name__)

PER_PAGE = 50    # expenses shown at once


def read_expense_form():
    """Read and check the expense form. Used by both "add" and "edit"."""
    # A refund is saved as a negative expense, so it lowers the total of its category
    amount = read_amount(request.form, 'amount_actual')
    if request.form.get('refund'):
        amount = -amount
    return {
        'category':      read_choice(request.form, 'category', 'category', CATEGORY_NAMES),
        'amount_actual': amount,
        'date':          read_date(request.form),
        'description':   read_text(request.form, 'description', 'Description', 255, required=False),
    }


def flash_budget_message(expense):
    """After saving, tell the user what is left in the budget of this category."""
    start, end = month_range(today())
    if not start <= expense.date < end:
        # Budgets are monthly, so other months do not change this one
        flash('Expense added.', 'success')
        return

    summary = get_monthly_summary(current_user.id)
    planned = summary['budget_by_category'].get(expense.category, 0)
    left    = round(planned - summary['by_category'].get(expense.category, 0), 2)

    if planned == 0:
        flash(f'Expense added. Tip: set a budget for {expense.category} to track overspending.', 'success')
    elif left < 0:
        flash(f'Expense added, but you are {money(-left)} over your {expense.category} budget this month.', 'error')
    else:
        flash(f'Expense added. {money(left)} left in your {expense.category} budget.', 'success')


def read_filters():
    """
    Read the search box from the address: /expenses?q=tim&category=Food&from=2026-12-01
    A value that makes no sense is ignored, so an old link never gives an error.
    """
    def as_date(name):
        try:
            return date.fromisoformat(request.args.get(name, ''))
        except ValueError:
            return None

    def as_amount(name):
        try:
            return read_amount(request.args, name, allow_zero=True) if request.args.get(name) else None
        except FormError:
            return None

    category = request.args.get('category', '')
    return {
        'q':        request.args.get('q', '').strip()[:100],
        'category': category if category in CATEGORY_NAMES else '',
        'from':     as_date('from'),
        'to':       as_date('to'),
        'min':      as_amount('min'),
        'max':      as_amount('max'),
    }


def search_expenses(filters):
    """Expenses of the user that match every filter."""
    query = Expense.query.filter_by(user_id=current_user.id)
    if filters['q']:
        # autoescape: a "%" typed by the user is searched as a normal character
        query = query.filter(Expense.description.icontains(filters['q'], autoescape=True))
    if filters['category']:
        query = query.filter_by(category=filters['category'])
    if filters['from']:
        query = query.filter(Expense.date >= filters['from'])
    if filters['to']:
        query = query.filter(Expense.date <= filters['to'])
    # abs(): a $30 refund is stored as -30, but the user searches for 30
    if filters['min'] is not None:
        query = query.filter(db.func.abs(Expense.amount_actual) >= filters['min'])
    if filters['max'] is not None:
        query = query.filter(db.func.abs(Expense.amount_actual) <= filters['max'])
    return query


@expense_bp.route('/expenses')
@login_required
def index():
    summary = get_monthly_summary(current_user.id)
    filters = read_filters()
    query   = search_expenses(filters)
    page    = query.order_by(Expense.date.desc(), Expense.id.desc()).paginate(per_page=PER_PAGE, error_out=False)

    return render_template('expense/index.html',
                           page=page,
                           filters=filters,
                           # Filters really used, to keep them when changing page
                           active={name: str(value) for name, value in filters.items() if value not in ('', None)},
                           found_total=query.with_entities(db.func.sum(Expense.amount_actual)).scalar() or 0,
                           spent_this_month=summary['total_expense'],
                           budget_map=summary['budget_by_category'],
                           spent_map=summary['by_category'],
                           month_start=month_range(today())[0],
                           month_end=month_range(today())[1],
                           categories=EXPENSE_CATEGORIES)


@expense_bp.route('/expenses/suggest')
@login_required
def suggest():
    """Category guessed from the shop name, asked by the quick add window."""
    return jsonify(category=suggest_category(current_user.id, request.args.get('text', '')[:255]))


def after_adding():
    """Where to go after adding: quick add returns to the page the user was on."""
    back = request.form.get('back', '')
    # Only addresses inside this site: "//evil.com" and "/\\evil.com" lead to other sites
    if back.startswith('/') and not back.startswith('//') and '\\' not in back:
        return redirect(back)
    return redirect(url_for('expense.index'))


@expense_bp.route('/expenses/add', methods=['GET', 'POST'])
@login_required
def add():
    if request.method == 'POST':
        try:
            expense = Expense(user_id=current_user.id, **read_expense_form())
            if is_double_click(expense):
                db.session.rollback()    # release the lock, nothing to save
                flash('This expense was already saved.', 'success')
                return after_adding()
            db.session.add(expense)
            db.session.commit()
            flash_budget_message(expense)
            return after_adding()
        except FormError as error:
            flash(str(error), 'error')
            if request.form.get('back'):
                return after_adding()    # quick add: show the message on the same page

    summary = get_monthly_summary(current_user.id)
    return render_template('expense/add.html',
                           categories=EXPENSE_CATEGORIES,
                           budget_map=summary['budget_by_category'],
                           spent_map=summary['by_category'],
                           today=today().isoformat())


@expense_bp.route('/expenses/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit(id):
    expense = Expense.query.filter_by(id=id, user_id=current_user.id).first_or_404()

    if request.method == 'POST':
        try:
            # The whole form is checked before anything is changed
            for field, value in read_expense_form().items():
                setattr(expense, field, value)
            expense.reminder = None    # checked by the user, so the reminder can go
            db.session.commit()
            flash('Expense updated.', 'success')
            return redirect(url_for('expense.index'))
        except FormError as error:
            flash(str(error), 'error')

    return render_template('expense/edit.html', expense=expense, categories=EXPENSE_CATEGORIES)


@expense_bp.route('/expenses/delete/<int:id>', methods=['POST'])
@login_required
def delete(id):
    expense = Expense.query.filter_by(id=id, user_id=current_user.id).first_or_404()
    remember_deleted('expense', expense)    # base.html then shows an "Undo" bar
    db.session.delete(expense)
    db.session.commit()
    return redirect(url_for('expense.index'))