# app/routes/recurring.py
# "Pay & bills" page, and the automatic entries.

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.models.expense import CATEGORY_NAMES, EXPENSE_CATEGORIES, Expense
from app.models.income import Income
from app.models.recurring_item import FREQUENCIES, RecurringItem
from app.services.entries import restore_deleted, undo_message
from app.services.forms import FormError, read_amount, read_choice, read_date, read_text, today
from app.services.money import copy_budgets
from app.services.recurring import add_due_items, get_reminders, next_occurrence

recurring_bp = Blueprint('recurring', __name__)


@recurring_bp.before_app_request
def add_automatic_entries():
    """Before showing a page, add the pay and bills that are due, and prepare the budgets."""
    if request.endpoint == 'static' or not current_user.is_authenticated:
        return
    add_due_items(current_user.id)
    copy_budgets(current_user.id)


@recurring_bp.app_context_processor
def share_with_base():
    """What base.html needs on every page: reminders, undo bar and quick add."""
    return {
        'pay_and_bill_reminders': lambda: get_reminders(current_user.id),
        'undo_message':           undo_message,
        'quick_categories':       EXPENSE_CATEGORIES,
    }


@recurring_bp.route('/undo', methods=['POST'])
@login_required
def undo_delete():
    """Put back the income or expense that was just deleted."""
    kind = restore_deleted(current_user.id)
    if kind is None:
        flash('There is nothing to restore.', 'error')
        return redirect(url_for('main.dashboard'))
    flash(f'{kind.capitalize()} restored.', 'success')
    return redirect(url_for(f'{kind}.index'))


@recurring_bp.route('/recurring/confirm', methods=['POST'])
@login_required
def confirm():
    """The user says that every automatic entry is correct: hide the reminders."""
    for model in (Income, Expense):
        model.query.filter(
            model.user_id == current_user.id, model.reminder.isnot(None)
        ).update({'reminder': None}, synchronize_session=False)
    db.session.commit()
    flash('Thanks, your pay and bills are up to date.', 'success')
    return redirect(url_for('main.dashboard'))


def read_recurring_form():
    """Read and check the form. Used by both "add" and "edit"."""
    kind = read_choice(request.form, 'kind', 'type', ('income', 'bill'))
    date = read_date(request.form, 'next_date', 'Next date')
    if date < today():
        raise FormError('The next date cannot be in the past. Add older entries yourself.')
    return {
        'kind':      kind,
        'name':      read_text(request.form, 'name', 'Name', 100),
        'amount':    read_amount(request.form, 'amount'),
        'frequency': read_choice(request.form, 'frequency', 'frequency', FREQUENCIES),
        'next_date': date,
        'day':       date.day,
        # Only bills have a category
        'category':  read_choice(request.form, 'category', 'category', CATEGORY_NAMES) if kind == 'bill' else None,
    }


@recurring_bp.route('/recurring', methods=['GET', 'POST'])
@login_required
def index():
    """List of items, with one form used to add or edit. /recurring?edit=3 edits item 3."""
    editing = None
    if request.args.get('edit', type=int):
        editing = RecurringItem.query.filter_by(
            id=request.args.get('edit', type=int), user_id=current_user.id
        ).first_or_404()

    if request.method == 'POST':
        try:
            item = editing or RecurringItem(user_id=current_user.id)
            # The whole form is checked before anything is changed
            for field, value in read_recurring_form().items():
                setattr(item, field, value)
            db.session.add(item)
            db.session.commit()
            flash(f'{item.name} saved. It will be added by itself on {item.next_date.strftime("%b %d, %Y")}.', 'success')
            return redirect(url_for('recurring.index'))
        except FormError as error:
            flash(str(error), 'error')

    items = RecurringItem.query.filter_by(user_id=current_user.id).order_by(RecurringItem.next_date).all()
    return render_template('income/recurring.html',
                           items=items,
                           editing=editing,
                           form=request.form,
                           frequencies=FREQUENCIES,
                           categories=EXPENSE_CATEGORIES,
                           today=today().isoformat())


@recurring_bp.route('/recurring/toggle/<int:id>', methods=['POST'])
@login_required
def toggle(id):
    """Pause or resume an item."""
    item = RecurringItem.query.filter_by(id=id, user_id=current_user.id).first_or_404()
    item.active = not item.active

    if item.active and item.next_date < today():
        # Skip the dates missed during the pause, so they are not all added at once
        while item.next_date < today():
            item.next_date = next_occurrence(item.next_date, item.frequency, item.day)

    db.session.commit()
    flash(f"{item.name} {'resumed' if item.active else 'paused'}.", 'success')
    return redirect(url_for('recurring.index'))


@recurring_bp.route('/recurring/delete/<int:id>', methods=['POST'])
@login_required
def delete(id):
    """Stop an item. The entries already added stay."""
    item = RecurringItem.query.filter_by(id=id, user_id=current_user.id).first_or_404()
    name = item.name    # keep the name for the message
    db.session.delete(item)
    db.session.commit()
    flash(f'{name} deleted. Entries already added are kept.', 'success')
    return redirect(url_for('recurring.index'))