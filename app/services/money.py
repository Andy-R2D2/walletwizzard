# app/services/money.py
# The ONE place where WalletWizzard calculates money.
# The dashboard, Goals page, health score, bot and PDF all read these numbers,
# so they can never disagree.
#
#   savings   = income - expenses - subscriptions not logged as expenses yet
#   available = money brought forward + savings - money sent to goals this month
#   free      = available - bills due before the next payday
#   safe      = free - what the goals still need this month

import math
import re
from datetime import date

from app import db
from app.models.budget import Budget
from app.models.expense import Expense
from app.models.goal import Goal
from app.models.goal_transfer import GoalTransfer
from app.models.income import Income
from app.models.recurring_item import RecurringItem
from app.models.subscription import Subscription
from app.models.user import User
from app.services.forms import today
from app.services.recurring import next_payday, occurrences_before


# ── Months ────────────────────────────────────────────────

def month_range(day):
    """First day of the month, and first day of the next month."""
    start = day.replace(day=1)
    end   = date(start.year + 1, 1, 1) if start.month == 12 else date(start.year, start.month + 1, 1)
    return start, end


def previous_month(day):
    """First day of the month before the given day."""
    return date(day.year - 1, 12, 1) if day.month == 1 else date(day.year, day.month - 1, 1)


def rows_between(model, user_id, start, end):
    """Rows of Income, Expense or GoalTransfer from "start" up to (not including) "end"."""
    return model.query.filter(
        model.user_id == user_id,
        model.date >= start,
        model.date < end
    ).all()


def rows_of_month(model, user_id, day):
    """All rows for the month containing this day."""
    return rows_between(model, user_id, *month_range(day))


def one_year_before(end):
    """Start of the 12 months that finish at "end" (which is always the 1st of a month)."""
    return end.replace(year=end.year - 1)


# ── Subscriptions ─────────────────────────────────────────

def monthly_cost(sub):
    """Cost of a subscription for one month (yearly ones are divided by 12)."""
    return round(sub.amount if sub.billing != 'yearly' else sub.amount / 12, 2)


def find_logged_subscriptions(subs, expenses, start):
    """
    Find subscriptions that were ALSO added as an expense, so they count once.
    "expenses" covers the last 12 months: a monthly subscription must match an expense
    of the month beginning at "start", a yearly one can match any of the 12 months.
    An expense matches when its description contains the subscription name
    and its amount is almost the same (taxes can change it a little).
    """
    logged = []
    unused = list(expenses)    # each expense can match only one subscription
    for sub in subs:
        # Whole words only, so a subscription called "Max" does not match "Maxi"
        pattern = r'(?<!\w)' + re.escape(sub.name.strip()) + r'(?!\w)'
        for expense in unused:
            if sub.billing != 'yearly' and expense.date < start:
                continue
            same_name   = re.search(pattern, expense.description or '', re.IGNORECASE)
            same_amount = abs(expense.amount_actual - sub.amount) <= sub.amount * 0.15 + 0.01
            if same_name and same_amount:
                logged.append(sub)
                unused.remove(expense)
                break
    return logged


# ── Monthly totals ────────────────────────────────────────

def get_month_totals(user_id, day):
    """Income, expenses, subscriptions and savings for the month containing this day."""
    start, end = month_range(day)
    return calculate_month(
        start,
        rows_between(Income, user_id, start, end),
        rows_between(Expense, user_id, one_year_before(end), end),
        Subscription.query.filter_by(user_id=user_id, active=True).all()
    )


def calculate_month(day, all_incomes, all_expenses, all_subs):
    """
    Same as get_month_totals, but from rows already loaded.
    "all_expenses" must go back 12 months, because of yearly subscriptions.
    """
    start, end = month_range(day)
    incomes    = [income for income in all_incomes if start <= income.date < end]
    expenses   = [expense for expense in all_expenses if start <= expense.date < end]
    last_year  = [expense for expense in all_expenses if one_year_before(end) <= expense.date < end]

    # Only count subscriptions that already existed during that month.
    # "<=" and not "<", because created_at is in UTC and can be a few hours ahead.
    subs = [sub for sub in all_subs if sub.created_at is None or sub.created_at.date() <= end]

    logged   = find_logged_subscriptions(subs, last_year, start)
    sub_cost = round(sum(monthly_cost(sub) for sub in subs), 2)
    sub_due  = round(sum(monthly_cost(sub) for sub in subs if sub not in logged), 2)

    total_income  = round(sum(income.amount for income in incomes), 2)
    total_expense = round(sum(expense.amount_actual for expense in expenses), 2)
    savings       = round(total_income - total_expense - sub_due, 2)

    # Spending per category
    by_category = {}
    for expense in expenses:
        by_category[expense.category] = round(
            by_category.get(expense.category, 0) + expense.amount_actual, 2
        )

    return {
        'total_income':  total_income,
        'total_expense': total_expense,
        'savings':       savings,
        'savings_rate':  round(savings / total_income * 100, 1) if total_income > 0 else 0.0,
        'sub_cost':      sub_cost,                       # full monthly cost
        'sub_due':       sub_due,                        # part not logged as an expense
        'sub_logged':    [sub.name for sub in logged],   # names counted once
        'sub_count':     len(subs),
        'by_category':   by_category,
        'expense_count': len(expenses),
        'income_count':  len(incomes),
    }


def get_brought_forward(user_id):
    """
    Money the user already had when this month began:
    starting balance + everything left over in the months since then.
    """
    user          = db.session.get(User, user_id)
    this_month, _ = month_range(today())

    if user.balance_date:
        first, total = user.balance_date, user.current_balance or 0.0
    else:
        # No balance set: start from $0 in the month the account was created
        first, total = user.created_at.date().replace(day=1), 0.0
    if first >= this_month:
        return round(total, 2)

    # Load everything once, then go through the months
    incomes   = rows_between(Income, user_id, first, this_month)
    expenses  = rows_between(Expense, user_id, one_year_before(first), this_month)
    transfers = rows_between(GoalTransfer, user_id, first, this_month)
    subs      = Subscription.query.filter_by(user_id=user_id, active=True).all()

    month = first
    while month < this_month:
        total += calculate_month(month, incomes, expenses, subs)['savings']
        _, month = month_range(month)
    return round(total - sum(transfer.amount for transfer in transfers), 2)


def set_balance(user, balance):
    """
    Save what the user has in the bank right now. The app works out what they
    had on the 1st, so entries already added this month are not counted twice.
    """
    start, _ = month_range(today())
    totals   = get_month_totals(user.id, start)
    sent     = sum(transfer.amount for transfer in rows_of_month(GoalTransfer, user.id, start))
    user.balance_date    = start
    user.start_from_zero = False
    user.current_balance = round(balance - (totals['total_income'] - totals['total_expense'] - sent), 2)


def get_monthly_summary(user_id):
    """Everything about the current month: totals, budgets, goals and available money."""
    day     = today()
    summary = get_month_totals(user_id, day)

    # Budgets of this month
    budgets = Budget.query.filter_by(user_id=user_id, month=day.month, year=day.year).all()
    summary['budget_by_category'] = {budget.category: budget.planned for budget in budgets}
    summary['total_planned']      = round(sum(budget.planned for budget in budgets), 2)

    # Money already sent to goals this month
    sent_by_goal = {}
    for transfer in rows_of_month(GoalTransfer, user_id, day):
        sent_by_goal[transfer.goal_id] = round(
            sent_by_goal.get(transfer.goal_id, 0) + transfer.amount, 2
        )
    summary['sent_to_goals'] = round(sum(sent_by_goal.values()), 2)

    # Can be negative when expenses are added after sending money to goals
    summary['brought_forward'] = get_brought_forward(user_id)
    summary['available'] = round(
        summary['brought_forward'] + summary['savings'] - summary['sent_to_goals'], 2
    )

    # Bills to pay before the next payday (or before next month, without a payday)
    items  = RecurringItem.query.filter_by(user_id=user_id, active=True).all()
    payday = next_payday(items)
    until  = payday or month_range(day)[1]
    bills  = sorted(
        (due, item.name, item.amount)
        for item in items if item.kind == 'bill'
        for due in occurrences_before(item, until)
    )
    summary['payday']         = payday
    summary['until']          = until
    summary['upcoming_bills'] = bills
    summary['bills_total']    = round(sum(amount for _, _, amount in bills), 2)
    summary['free']           = round(summary['available'] - summary['bills_total'], 2)

    # Active goals, with their plan for this month
    goals = Goal.query.filter_by(user_id=user_id, achieved=False).all()
    has_money = summary['total_income'] > 0 or summary['available'] > 0
    summary['goals']      = goals
    summary['goal_plans'] = build_goal_plans(goals, summary['free'], has_money, sent_by_goal, day)

    # Safe to spend: what is left once bills and goals are covered, shared between the days left
    summary['for_goals']  = round(sum(plan['suggested'] for plan in summary['goal_plans']), 2)
    summary['safe_total'] = round(summary['free'] - summary['for_goals'], 2)
    summary['days_left']  = max(1, (until - day).days)
    summary['safe_daily'] = round_down(max(0.0, summary['safe_total']) / summary['days_left'])
    summary['has_money']  = has_money

    # Same number if nothing was set aside for goals, shown when goals use everything
    summary['daily_without_goals'] = round_down(max(0.0, summary['free']) / summary['days_left'])
    return summary


def copy_budgets(user_id):
    """
    At the start of a month, copy the budgets of the most recent month.
    Done once per month, so a budget removed by the user does not come back.
    """
    this_month, _ = month_range(today())
    if db.session.query(User.budget_month).filter_by(id=user_id).scalar() == this_month:
        return    # already done, which is the usual case

    # Lock the user: two pages opened together must not copy twice
    user = User.query.filter_by(id=user_id).populate_existing().with_for_update().one()
    if user.budget_month != this_month:
        user.budget_month = this_month

        # Most recent budgets, this month included
        latest = Budget.query.filter_by(user_id=user_id).order_by(Budget.year.desc(), Budget.month.desc()).first()
        if latest and (latest.year, latest.month) < (this_month.year, this_month.month):
            for old in Budget.query.filter_by(user_id=user_id, month=latest.month, year=latest.year).all():
                db.session.add(Budget(user_id=user_id, category=old.category, planned=old.planned,
                                      month=this_month.month, year=this_month.year))
    db.session.commit()


# ── Goals ─────────────────────────────────────────────────

def months_left(deadline, day):
    """Months until the deadline, counting this month. Never less than 1."""
    return max(1, (deadline.year - day.year) * 12 + deadline.month - day.month + 1)


def round_up(amount):
    """Round up to the next cent, so the last month never falls short."""
    return math.ceil(round(amount * 100, 4)) / 100


def round_down(amount):
    """Round down to the cent, so "safe to spend" is never too high."""
    return math.floor(round(amount * 100, 4)) / 100


def build_goal_plans(goals, available, has_money, sent_by_goal, day):
    """
    Decide how much each goal needs this month, and how much can be paid.
    The money is handed out goal by goal, earliest deadline first,
    so the same dollar is never promised to two goals.
    """
    left  = max(0.0, available)
    plans = []

    for goal in sorted(goals, key=lambda g: (g.deadline or date.max, g.id)):
        deadline = goal.deadline or day
        sent     = sent_by_goal.get(goal.id, 0.0)

        # What was missing at the start of the month, spread over the months left
        missing   = round(goal.remaining + sent, 2)
        needed    = min(missing, round_up(missing / months_left(deadline, day)))
        still     = min(goal.remaining, max(0.0, round(needed - sent, 2)))
        suggested = round(min(still, left), 2)
        left      = round(left - suggested, 2)

        pace  = round(sent + suggested, 2)           # what the goal gets this month
        short = max(0.0, round(needed - pace, 2))    # what it still lacks

        if deadline < day:
            status = 'overdue'
        elif not has_money and sent == 0:
            status = 'waiting'                       # impossible to judge without money
        elif short == 0:
            status = 'on_track'
        else:
            status = 'behind'

        plans.append({
            'goal':      goal,
            'needed':    needed,       # needed this month to respect the deadline
            'missing':   missing,      # still to save when the month began
            'months_left': months_left(deadline, day),
            'sent':      sent,         # already sent this month
            'suggested': suggested,    # amount proposed on the Goals page
            'short':     short,
            'months':    math.ceil(round(missing / pace, 6)) if pace > 0 else None,
            'status':    status,
        })
    return plans


# ── Forecast ──────────────────────────────────────────────

def get_savings_forecast(user_id, months=12):
    """
    Project savings over the next months.
    Uses the average of the last 3 full months that have an income.
    New users have no history yet, so their current month is used instead.
    """
    history = []
    day     = today()
    for _ in range(3):
        day    = previous_month(day)
        totals = get_month_totals(user_id, day)
        if totals['total_income'] > 0:
            history.append(totals['savings'])

    if history:
        monthly = round(sum(history) / len(history), 2)
        basis   = 'your last full month' if len(history) == 1 else f'the average of your last {len(history)} full months'
    else:
        monthly = get_month_totals(user_id, today())['savings']
        basis   = 'this month so far'

    forecast = []
    start    = today().replace(day=1)
    for number in range(1, months + 1):
        _, start = month_range(start)    # move to the next month
        forecast.append({
            'month':      start.strftime('%b %Y'),
            'monthly':    monthly,
            'cumulative': round(monthly * number, 2),
            'basis':      basis,
        })
    return forecast


# ── Sending money to goals ────────────────────────────────

def refresh_achieved(goal):
    """A goal is achieved as soon as its target is reached, and only then."""
    goal.achieved = goal.saved_amount >= goal.target_amount


def send_to_goal(goal, amount):
    """Add money to a goal and keep a record of it. Never goes over the target."""
    amount = round(min(amount, goal.remaining), 2)
    if amount <= 0:
        return 0.0
    db.session.add(GoalTransfer(user_id=goal.user_id, goal_id=goal.id, amount=amount, date=today()))
    goal.saved_amount = round(goal.saved_amount + amount, 2)
    refresh_achieved(goal)
    return amount


def take_from_goal(goal, amount):
    """Take money out of a goal. It becomes available again."""
    amount = round(min(amount, goal.saved_amount), 2)
    if amount <= 0:
        return 0.0
    # A negative transfer cancels the earlier ones in every total
    db.session.add(GoalTransfer(user_id=goal.user_id, goal_id=goal.id, amount=-amount, date=today()))
    goal.saved_amount = round(goal.saved_amount - amount, 2)
    refresh_achieved(goal)
    return amount


def delete_goal(goal):
    """Delete a goal and give back the money that was still in it."""
    returned = goal.saved_amount or 0.0
    if returned > 0:
        db.session.add(GoalTransfer(user_id=goal.user_id, goal_id=None, amount=-returned, date=today()))
    db.session.delete(goal)
    return returned


def undo_transfer(transfer):
    """Cancel a transfer: the goal goes back to what it was, and the record is deleted."""
    goal = transfer.goal
    goal.saved_amount = max(0.0, round(goal.saved_amount - transfer.amount, 2))
    refresh_achieved(goal)
    db.session.delete(transfer)