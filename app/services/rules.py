# app/services/rules.py
# Alerts shown on the dashboard.
# All totals come from money.py, so alerts always match the other pages.

from sqlalchemy import extract, func

from app import db
from app.models.expense import Expense
from app.services.forms import money, today
from app.services.money import get_month_totals, get_monthly_summary, previous_month


def check_missing_income(summary):
    """Warn users who added expenses or subscriptions, but no income this month."""
    if summary['total_income'] > 0:
        return []
    if summary['available'] >= 0 and summary['brought_forward'] > 0:
        return []    # living on the money they already had
    if summary['total_expense'] == 0 and summary['sub_cost'] == 0:
        return []    # nothing entered yet: a new user, not a problem

    return [{
        'type':    'missing_income',
        'message': f"You have {money(summary['total_expense'] + summary['sub_due'])} of spending this month "
                   'but no income yet. Add your income to see your real savings.'
    }]


def check_sent_too_much(summary):
    """Warn when goals received more money than the user really has left."""
    if summary['sent_to_goals'] == 0 or summary['available'] >= 0:
        return []
    return [{
        'type':    'sent_too_much',
        'message': f"You sent {money(-summary['available'])} more to your goals than you have left this month. "
                   'Undo a transfer on the Goals page to fix it.'
    }]


def check_bills(summary):
    """Warn when the bills due before the next payday cost more than what is left."""
    if summary['bills_total'] == 0 or summary['free'] >= 0:
        return []
    return [{
        'type':    'bills',
        'message': f"You need {money(-summary['free'])} more to cover your bills before "
                   f"{summary['until'].strftime('%b %d')}."
    }]


def check_overspending(summary):
    """Compare the budget of each category with what was really spent."""
    alerts = []
    for category, planned in summary['budget_by_category'].items():
        actual = summary['by_category'].get(category, 0)
        if actual > planned:
            overspend = round(actual - planned, 2)
            alerts.append({
                'type':      'overspend',
                'category':  category,
                'actual':    actual,
                'planned':   planned,
                'overspend': overspend,
                'message':   f'Your {category} spending is {money(overspend)} over budget this month.'
            })
    return alerts


def check_subscription_load(summary):
    """Warn when there are many subscriptions, or when they use over 20% of income."""
    alerts = []
    count  = summary['sub_count']
    cost   = summary['sub_cost']
    income = summary['total_income']

    if count >= 5:
        alerts.append({
            'type':    'subscription_count',
            'message': f'You have {count} active subscriptions costing {money(cost)} a month. Consider reviewing them.'
        })

    if income > 0 and cost > income * 0.2:
        pct = round(cost / income * 100, 1)
        alerts.append({
            'type':    'subscription_ratio',
            'message': f'Subscriptions use {pct}% of your monthly income ({money(cost)} of {money(income)}).'
        })
    return alerts


def check_savings_rate(summary):
    """Warn when less than 10% of the income is left."""
    if summary['total_income'] == 0 or summary['savings_rate'] >= 10:
        return []

    if summary['savings'] < 0:
        message = f"You spent {money(-summary['savings'])} more than you earned this month."
    else:
        message = f"Your savings rate is {summary['savings_rate']}% this month. Try to reach at least 10%."
    return [{'type': 'low_savings', 'message': message}]


def check_anomalies(user_id, summary):
    """Detect categories where spending is 240% (or more) above last month."""
    alerts   = []
    previous = get_month_totals(user_id, previous_month(today()))['by_category']

    for category, amount in summary['by_category'].items():
        before = previous.get(category, 0)
        if before > 0 and (amount - before) / before * 100 >= 240:
            alerts.append({
                'type':     'anomaly',
                'category': category,
                'message':  f'Your {category} spending is much higher than last month: '
                            f'{money(amount)} instead of {money(before)}.'
            })
    return alerts


def detect_anomalies(user_id):
    """
    Anomaly detection.
    Flags any expense category where spending this month
    is more than 2 standard deviations above the historical average
    across all previous months on record.
    check_anomalies() covers users who do not have enough history yet.
    """
    now        = today()
    anomalies  = []

    # Get all distinct categories the user has expenses in
    categories = db.session.query(Expense.category).filter(
        Expense.user_id == user_id
    ).distinct().all()
    categories = [c[0] for c in categories]

    for category in categories:
        # Sum per month for this category (all history)
        monthly_totals = db.session.query(
            extract('year',  Expense.date).label('yr'),
            extract('month', Expense.date).label('mo'),
            func.sum(Expense.amount_actual).label('total')
        ).filter(
            Expense.user_id  == user_id,
            Expense.category == category
        ).group_by('yr', 'mo').all()

        if len(monthly_totals) < 2:
            # Not enough history
            continue

        # Current month total
        current_total = next(
            (r.total for r in monthly_totals
             if int(r.yr) == now.year and int(r.mo) == now.month),
            0.0
        )

        # Historical totals excluding current month
        history = [
            r.total for r in monthly_totals
            if not (int(r.yr) == now.year and int(r.mo) == now.month)
        ]

        if not history:
            continue

        mean   = sum(history) / len(history)
        std    = (sum((x - mean) ** 2 for x in history) / len(history)) ** 0.5

        if std == 0:
            continue

        z_score = (current_total - mean) / std

        if z_score > 2.0:
            pct_above = round(((current_total - mean) / mean) * 100, 1) if mean > 0 else 0
            anomalies.append({
                'type':          'anomaly',
                'category':      category,
                'current':       round(current_total, 2),
                'historical_avg': round(mean, 2),
                'z_score':       round(z_score, 2),
                'pct_above':     pct_above,
                'message':       f'Your {category} spending is higher than usual: {money(current_total)} this month, '
                                 f'compared with {money(mean)} in a normal month.'
            })

    return anomalies


def get_goal_insights(summary):
    """One message per active goal, based on the plans made in money.py."""
    insights = []
    for plan in summary['goal_plans']:
        name = plan['goal'].name

        if plan['status'] == 'on_track':
            message = f'"{name}" is on schedule.'
            if plan['suggested'] > 0:
                message += f" Send it {money(plan['suggested'])} this month to keep it that way."
        elif plan['status'] == 'overdue':
            message = f'"{name}" has passed its target date with {money(plan["goal"].remaining)} to go. Choose a new date.'
        elif plan['status'] == 'waiting':
            message = f'Add this month\'s income or your balance to see if "{name}" is on schedule.'
        else:
            message = f'"{name}" needs {money(plan["short"])} more this month.'
            if plan['months']:
                message += f" At this pace, it needs {plan['months']} months."

        insights.append({'goal': name, 'status': plan['status'], 'message': message})
    return insights


def run_all_insights(user_id, summary=None):
    """Run every rule. Returns the alerts and the goal messages separately."""
    summary = summary or get_monthly_summary(user_id)

    alerts  = check_missing_income(summary)
    alerts += check_sent_too_much(summary)
    alerts += check_bills(summary)
    alerts += check_overspending(summary)
    alerts += check_subscription_load(summary)
    alerts += check_savings_rate(summary)

    # Both checks look for unusual spending: keep only one alert per category
    unusual = detect_anomalies(user_id)
    flagged = {alert['category'] for alert in unusual}
    unusual += [alert for alert in check_anomalies(user_id, summary) if alert['category'] not in flagged]

    return alerts + unusual, get_goal_insights(summary)