from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user

from app import db
from app.models.budget import Budget
from app.models.expense import CATEGORY_NAMES, EXPENSE_CATEGORIES
from app.services.forms import FormError, money, read_amount, today
from app.services.money import get_month_totals

budget_bp = Blueprint('budget', __name__)


def find_budget(category):
    """This month's budget for a category, or None."""
    now = today()
    return Budget.query.filter_by(
        user_id=current_user.id, category=category, month=now.month, year=now.year
    ).first()


@budget_bp.route('/budget')
@login_required
def index():
    now     = today()
    budgets = Budget.query.filter_by(user_id=current_user.id, month=now.month, year=now.year).all()
    totals  = get_month_totals(current_user.id, now)

    return render_template('budget/index.html',
                           budget_map={b.category: b for b in budgets},    # category -> budget
                           spent_map=totals['by_category'],                # category -> spent this month
                           total_planned=sum(b.planned for b in budgets),
                           all_categories=EXPENSE_CATEGORIES,
                           monthly_income=totals['total_income'],
                           now=now)


@budget_bp.route('/budget/set/<string:category>', methods=['GET', 'POST'])
@login_required
def set_budget(category):
    """Create a budget, or change it at any time."""
    if category not in CATEGORY_NAMES:
        flash('Invalid category.', 'error')
        return redirect(url_for('budget.index'))

    now    = today()
    budget = find_budget(category)

    if request.method == 'POST':
        try:
            planned = read_amount(request.form, 'planned', 'Budget')
        except FormError as error:
            flash(str(error), 'error')
            return render_template('budget/set.html', category=category, budget=budget, now=now)

        # Warn when one category uses more than 40% of the monthly income
        income = get_month_totals(current_user.id, now)['total_income']
        if income > 0 and planned > income * 0.40:
            pct = round(planned / income * 100, 1)
            flash(f'Your {category} budget ({money(planned)}) is {pct}% of your monthly income. '
                  'Consider reducing it.', 'error')

        if budget is None:
            budget = Budget(user_id=current_user.id, category=category, month=now.month, year=now.year)
            db.session.add(budget)
        budget.planned = planned
        db.session.commit()
        flash(f'{category} budget set to {money(planned)}.', 'success')
        return redirect(url_for('budget.index'))

    return render_template('budget/set.html', category=category, budget=budget, now=now)


@budget_bp.route('/budget/remove/<string:category>', methods=['POST'])
@login_required
def remove(category):
    """Stop following a category. The expenses are not touched."""
    budget = find_budget(category)
    if budget:
        db.session.delete(budget)
        db.session.commit()
        flash(f'{category} budget removed.', 'success')
    return redirect(url_for('budget.index'))