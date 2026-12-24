# app/services/recurring.py
# Dates and automatic entries for recurring pay and bills.

import calendar
from datetime import date, timedelta

from app import db
from app.models.expense import Expense
from app.models.income import Income
from app.models.recurring_item import RecurringItem
from app.services.forms import today


# Text shown in the reminder after an automatic entry
PERIODS = {
    'weekly':        'for this week',
    'biweekly':      'for these 2 weeks',
    'twice_monthly': 'for this half of the month',
    'monthly':       'for this month',
}


def last_day(year, month):
    """Number of days in a month."""
    return calendar.monthrange(year, month)[1]


def next_occurrence(current, frequency, day):
    """The date that follows "current" for this frequency."""
    if frequency == 'weekly':
        return current + timedelta(days=7)
    if frequency == 'biweekly':
        return current + timedelta(days=14)

    end = last_day(current.year, current.month)
    if frequency == 'twice_monthly':
        if current.day < 15:
            return current.replace(day=15)
        if current.day < end:
            return current.replace(day=end)

    # First of next month, then the right day in it
    following = current.replace(day=1) + timedelta(days=32)
    wanted    = 15 if frequency == 'twice_monthly' else day
    return date(following.year, following.month, min(wanted, last_day(following.year, following.month)))


def occurrences_before(item, end):
    """All the coming dates of an item, up to (but not including) "end"."""
    dates   = []
    current = item.next_date
    while current < end:
        dates.append(current)
        current = next_occurrence(current, item.frequency, item.day)
    return dates


def next_payday(items):
    """Date of the next automatic income, or None if there is none."""
    return min((item.next_date for item in items if item.kind == 'income'), default=None)


def add_due_items(user_id):
    """
    Add every pay and bill that is due, including the ones missed
    while the user was away. Returns how many entries were added.
    """
    due = RecurringItem.query.filter(
        RecurringItem.user_id == user_id,
        RecurringItem.active.is_(True),
        RecurringItem.next_date <= today()
    )
    if due.first() is None:
        return 0    # nothing to do, which is the usual case

    # Lock the rows: if two pages open together, only one of them adds the entries
    added = 0
    for item in due.populate_existing().with_for_update().all():
        while item.next_date <= today():
            if item.kind == 'income':
                db.session.add(Income(user_id=user_id, source=item.name, amount=item.amount,
                                      date=item.next_date, description='Added automatically',
                                      reminder=PERIODS[item.frequency]))
            else:
                db.session.add(Expense(user_id=user_id, category=item.category, amount_actual=item.amount,
                                       date=item.next_date, description=item.name,
                                       reminder=PERIODS[item.frequency]))
            item.next_date = next_occurrence(item.next_date, item.frequency, item.day)
            added += 1
    db.session.commit()
    return added


def get_reminders(user_id):
    """Automatic entries the user has not checked yet, newest first."""
    pays  = Income.query.filter(Income.user_id == user_id, Income.reminder.isnot(None)).all()
    bills = Expense.query.filter(Expense.user_id == user_id, Expense.reminder.isnot(None)).all()

    # Same shape for both, so the page can show them in one list
    reminders  = [{'kind': 'income', 'id': pay.id, 'name': pay.source, 'amount': pay.amount,
                   'date': pay.date, 'period': pay.reminder} for pay in pays]
    reminders += [{'kind': 'bill', 'id': bill.id, 'name': bill.description, 'amount': bill.amount_actual,
                   'date': bill.date, 'period': bill.reminder} for bill in bills]
    return sorted(reminders, key=lambda reminder: reminder['date'], reverse=True)