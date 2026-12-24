from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required, current_user

from app import db
from app.services.forms import FormError, money, read_amount, today
from app.services.health_score import compute_health_score
from app.services.money import get_monthly_summary, get_savings_forecast, set_balance
from app.services.rules import run_all_insights

main_bp = Blueprint('main', __name__)

# Lets every page write {{ amount|money }} to show $1,234.50
main_bp.add_app_template_filter(money, 'money')


@main_bp.route('/')
def index():
    return render_template('welcome.html')


@main_bp.route('/dashboard')
@login_required
def dashboard():
    # Calculate the month once, then share it with the alerts and the health score
    summary               = get_monthly_summary(current_user.id)
    alerts, goal_insights = run_all_insights(current_user.id, summary)

    return render_template('dashboard.html',
                           user=current_user,
                           alerts=alerts,
                           goal_insights=goal_insights,
                           summary=summary,
                           health=compute_health_score(current_user.id, summary),
                           forecast=get_savings_forecast(current_user.id, months=12),
                           planned_by_category=summary['budget_by_category'],
                           now=today())


@main_bp.route('/balance', methods=['GET', 'POST'])
@login_required
def balance():
    """Lets the user enter what they really have in the bank."""
    if request.method == 'POST':
        try:
            amount = read_amount(request.form, 'balance', 'Balance', allow_zero=True, allow_negative=True)
            set_balance(current_user, amount)
            db.session.commit()
            flash(f'Balance set to {money(amount)}.', 'success')
            return redirect(url_for('main.dashboard'))
        except FormError as error:
            flash(str(error), 'error')

    return render_template('income/balance.html', summary=get_monthly_summary(current_user.id))