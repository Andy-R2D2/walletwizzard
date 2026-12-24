# app/services/health_score.py
from sqlalchemy import extract

from app.models.budget import Budget
from app.models.expense import Expense
from app.services.forms import today
from app.services.money import get_monthly_summary


def compute_health_score(user_id, summary=None):
    """
    Weighted formula: 6 factors, each scored from 0 to 100.
    Final score = weighted average, rounded to the nearest whole number.

    Factors and weights (total = 100%):
      1. Savings rate          — 30%
      2. Spending vs budget    — 25%
      3. Subscription load     — 15%
      4. Goals on schedule     — 15%
      5. Budget coverage       — 10%
      6. Spending consistency  — 5%
    """
    summary = summary or get_monthly_summary(user_id)
    now     = today()

    # ── 1. Savings rate (0-100) ──────────────────────────
    # 20%+ savings rate = 100, 0% = 0, negative = 0
    savings_rate  = max(0.0, summary['savings_rate'])
    savings_score = min(100.0, (savings_rate / 20.0) * 100)

    # ── 2. Spending vs budget (0-100) ────────────────────
    # Each category gets its own score: within budget = 100, 50% over = 50, 100% over = 0
    budget_by_cat = summary['budget_by_category']
    actual_by_cat = summary['by_category']
    total_planned = sum(budget_by_cat.values())
    total_actual  = sum(actual_by_cat.get(c, 0) for c in budget_by_cat)

    category_scores = [
        max(0.0, min(100.0, (2 - actual_by_cat.get(category, 0) / planned) * 100))
        for category, planned in budget_by_cat.items() if planned > 0
    ]
    over_count = sum(1 for c, planned in budget_by_cat.items() if actual_by_cat.get(c, 0) > planned)

    if category_scores:
        # Half average, half worst category: an unused budget cannot hide an overspent one
        average        = sum(category_scores) / len(category_scores)
        spending_score = (average + min(category_scores)) / 2
    else:
        spending_score = 50.0   # neutral if no budgets set yet

    # ── 3. Subscription load (0-100) ─────────────────────
    # sub_cost / income — ideal < 10%, bad > 30%
    income   = summary['total_income']
    sub_cost = summary['sub_cost']

    if income > 0:
        sub_ratio  = sub_cost / income
        # 0% = 100, 10% = 100, 30%+ = 0
        sub_score  = max(0.0, min(100.0, (1 - max(0, (sub_ratio - 0.10) / 0.20)) * 100))
    else:
        sub_score = 50.0

    # ── 4. Goals on schedule (0-100) ──────────────────────
    # Share of the goals that receive enough money this month.
    # Creating a new goal no longer lowers the score by itself.
    plans  = summary['goal_plans']
    judged = [plan for plan in plans if plan['status'] != 'waiting']
    on_schedule = sum(1 for plan in judged if plan['status'] == 'on_track')
    goal_score  = on_schedule / len(judged) * 100 if judged else 50.0   # neutral if no goals

    # ── 5. Budget coverage (0-100) ────────────────────────
    # How many of the 9 categories have a budget set this month?
    budgets_set    = Budget.query.filter_by(
        user_id=user_id,
        month=now.month,
        year=now.year
    ).count()
    coverage_score = min(100.0, (budgets_set / 9) * 100)

    # ── 6. Spending consistency (0-100) ───────────────────
    # Compare this month's expense count vs last month
    # More consistent spending = higher score
    last_month = now.month - 1 if now.month > 1 else 12
    last_year  = now.year if now.month > 1 else now.year - 1

    this_count = Expense.query.filter(
        Expense.user_id == user_id,
        extract('month', Expense.date) == now.month,
        extract('year',  Expense.date) == now.year
    ).count()

    last_count = Expense.query.filter(
        Expense.user_id == user_id,
        extract('month', Expense.date) == last_month,
        extract('year',  Expense.date) == last_year
    ).count()

    if last_count > 0:
        consistency    = 1 - abs(this_count - last_count) / max(this_count, last_count)
        consistency_score = max(0.0, min(100.0, consistency * 100))
    else:
        consistency_score = 50.0

    # ── Weighted final score ──────────────────────────────
    weights = {
        'savings':     0.30,
        'spending':    0.25,
        'subs':        0.15,
        'goals':       0.15,
        'coverage':    0.10,
        'consistency': 0.05,
    }

    raw_score = (
        savings_score     * weights['savings']     +
        spending_score    * weights['spending']    +
        sub_score         * weights['subs']        +
        goal_score        * weights['goals']       +
        coverage_score    * weights['coverage']    +
        consistency_score * weights['consistency']
    )

    final_score = round(raw_score)

    # ── Label ─────────────────────────────────────────────
    if income == 0:
        label = 'Not enough data'   # impossible to judge without an income
        color = '#8FA3B0'
    elif final_score >= 80:
        label = 'Excellent'
        color = '#63D9B4'
    elif final_score >= 60:
        label = 'Good'
        color = '#63D9B4'
    elif final_score >= 40:
        label = 'Fair'
        color = '#FCD34D'
    else:
        label = 'At risk'
        color = '#FCA5A5'

    # ── Factor breakdown for dashboard display ────────────
    factors = [
        {
            'name':  'Savings rate',
            'score': round(savings_score),
            'pct':   savings_rate,
            'note':  f'{savings_rate:.1f}% savings rate (target: 20%+)'
        },
        {
            'name':  'Spending vs budget',
            'score': round(spending_score),
            'pct':   round(total_actual / total_planned * 100, 1) if total_planned > 0 else 0,
            'note':  f'${total_actual:.0f} spent of ${total_planned:.0f} budgeted, {over_count} category(ies) over'
        },
        {
            'name':  'Subscription load',
            'score': round(sub_score),
            'pct':   round(sub_cost / income * 100, 1) if income > 0 else 0,
            'note':  f'${sub_cost:.0f}/mo in subscriptions ({round(sub_cost/income*100,1) if income > 0 else 0}% of income)'
        },
        {
            'name':  'Goals on schedule',
            'score': round(goal_score),
            'pct':   round(goal_score),
            'note':  f'{on_schedule} of {len(plans)} goal(s) on schedule this month'
        },
        {
            'name':  'Budget coverage',
            'score': round(coverage_score),
            'pct':   round(coverage_score),
            'note':  f'{budgets_set} of 9 categories budgeted'
        },
        {
            'name':  'Consistency',
            'score': round(consistency_score),
            'pct':   round(consistency_score),
            'note':  f'{this_count} expense(s) this month vs {last_count} last month'
        },
    ]

    return {
        'score':   final_score,
        'label':   label,
        'color':   color,
        'factors': factors,
        'breakdown': {
            'savings':     round(savings_score),
            'spending':    round(spending_score),
            'subs':        round(sub_score),
            'goals':       round(goal_score),
            'coverage':    round(coverage_score),
            'consistency': round(consistency_score),
        }
    }