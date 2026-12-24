from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user

from app import db
from app.models.goal import Goal
from app.models.goal_transfer import GoalTransfer
from app.models.user import User
from app.services.forms import FormError, money, read_amount, read_deadline, read_text, today
from app.services.money import (
    delete_goal, get_month_totals, get_monthly_summary, month_range, months_left, previous_month,
    refresh_achieved, rows_of_month, send_to_goal, take_from_goal, undo_transfer,
)

goal_bp = Blueprint('goal', __name__)

MAX_GOALS = 5


def lock_user():
    """
    Make requests of the same user wait for each other until the next commit.
    Without this, two clicks at the same moment could both use the same money.
    """
    db.session.query(User.id).filter_by(id=current_user.id).with_for_update().first()


def page_is_outdated(summary):
    """
    The page remembers how much was already sent when it was opened.
    If that changed (double click, second tab), its numbers are out of date.
    """
    if request.form.get('already_sent') == f"{summary['sent_to_goals']:.2f}":
        return False
    flash('Your goals changed since you opened the page. Check the new amounts and try again.', 'error')
    return True


def suggest_emergency_fund():
    """Three months of spending (based on last month), or $1,000 without history."""
    spent = get_month_totals(current_user.id, previous_month(today()))['total_expense']
    return round(spent * 3, -1) if spent > 0 else 1000


def read_goal_form(goal=None):
    """Read and check the goal form. Used by both "add" and "edit"."""
    # When editing, an old date may stay as it is, but a new one must be in the future
    same_date = goal and goal.deadline and request.form.get('deadline') == goal.deadline.isoformat()
    return {
        'name':          read_text(request.form, 'name', 'Goal name', 100),
        'target_amount': read_amount(request.form, 'target_amount', 'Target amount'),
        'saved_amount':  read_amount(request.form, 'saved_amount', 'Saved amount', allow_zero=True),
        'deadline':      goal.deadline if same_date else read_deadline(request.form),
    }


@goal_bp.route('/goals')
@login_required
def index():
    summary   = get_monthly_summary(current_user.id)
    achieved  = Goal.query.filter_by(user_id=current_user.id, achieved=True).order_by(Goal.created_at.desc()).all()
    transfers = sorted(rows_of_month(GoalTransfer, current_user.id, today()), key=lambda t: t.id, reverse=True)

    return render_template('goal/index.html',
                           summary=summary,
                           plans=summary['goal_plans'],
                           achieved=achieved,
                           transfers=transfers,
                           emergency_fund=suggest_emergency_fund(),
                           max_goals=MAX_GOALS)


@goal_bp.route('/goals/fund', methods=['POST'])
@login_required
def fund():
    """Send available money to one or more goals."""
    lock_user()
    summary = get_monthly_summary(current_user.id)

    if page_is_outdated(summary):
        return redirect(url_for('goal.index'))

    try:
        # Read every amount first, so nothing is saved if one of them is wrong
        amounts = [
            (goal, min(read_amount(request.form, f'amount_{goal.id}', f'Amount for "{goal.name}"', allow_zero=True),
                       goal.remaining))    # never go over the target
            for goal in summary['goals']
        ]
        total = round(sum(amount for _, amount in amounts), 2)
        if total == 0:
            raise FormError('Enter an amount for at least one goal.')
        if total > summary['free']:
            raise FormError(f"You entered {money(total)}, but only {money(max(0, summary['free']))} is available.")
    except FormError as error:
        flash(str(error), 'error')
        return redirect(url_for('goal.index'))

    for goal, amount in amounts:
        send_to_goal(goal, amount)
        if amount > 0 and goal.achieved:
            flash(f'Goal "{goal.name}" achieved!', 'success')
    db.session.commit()

    flash(f'{money(total)} added to your goals. Remember to move the real money to your savings account.', 'success')
    return redirect(url_for('goal.index'))


@goal_bp.route('/goals/undo/<int:id>', methods=['POST'])
@login_required
def undo(id):
    """Cancel a transfer made this month."""
    lock_user()
    transfer   = GoalTransfer.query.filter(
        GoalTransfer.id == id,
        GoalTransfer.user_id == current_user.id,
        GoalTransfer.goal_id.isnot(None)    # the goal still exists
    ).first_or_404()
    start, end = month_range(today())

    if start <= transfer.date < end:
        amount, name = transfer.amount, transfer.goal.name    # keep them for the message
        undo_transfer(transfer)
        db.session.commit()
        flash(f'Transfer of {money(abs(amount))} for "{name}" cancelled.', 'success')
    else:
        flash('Only transfers from this month can be undone.', 'error')
    return redirect(url_for('goal.index'))


@goal_bp.route('/goals/withdraw/<int:id>', methods=['POST'])
@login_required
def withdraw(id):
    """Take money out of a goal, for example to buy what it was for."""
    lock_user()
    goal = Goal.query.filter_by(id=id, user_id=current_user.id).first_or_404()
    if page_is_outdated(get_monthly_summary(current_user.id)):
        return redirect(url_for('goal.index'))

    try:
        amount = read_amount(request.form, 'amount')
        if amount > goal.saved_amount:
            raise FormError(f'"{goal.name}" only has {money(goal.saved_amount)}.')
        take_from_goal(goal, amount)
        db.session.commit()
        flash(f'{money(amount)} taken out of "{goal.name}" and available again. '
              'If you spent it, add the expense too.', 'success')
    except FormError as error:
        flash(str(error), 'error')
    return redirect(url_for('goal.index'))


@goal_bp.route('/goals/add', methods=['GET', 'POST'])
@login_required
def add():
    count = Goal.query.filter_by(user_id=current_user.id, achieved=False).count()
    if count >= MAX_GOALS:
        flash(f'You can have a maximum of {MAX_GOALS} active goals. Complete or delete one first.', 'error')
        return redirect(url_for('goal.index'))

    if request.method == 'POST':
        try:
            values = read_goal_form()
            goal   = Goal(user_id=current_user.id,
                          target_months=months_left(values['deadline'], today()),
                          **values)
            refresh_achieved(goal)    # the money may already be saved
            db.session.add(goal)
            db.session.commit()
            flash(f'Goal "{goal.name}" created!', 'success')
            return redirect(url_for('goal.index'))
        except FormError as error:
            flash(str(error), 'error')

    # request.values keeps what the user typed when there was a mistake,
    # and lets a link fill the form (used by the emergency fund suggestion)
    return render_template('goal/add.html', count=count, max_goals=MAX_GOALS, form=request.values)


@goal_bp.route('/goals/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit(id):
    goal = Goal.query.filter_by(id=id, user_id=current_user.id).first_or_404()

    if request.method == 'POST':
        try:
            # The whole form is checked before anything is changed
            for field, value in read_goal_form(goal).items():
                setattr(goal, field, value)
            refresh_achieved(goal)
            db.session.commit()
            flash('Goal updated.', 'success')
            return redirect(url_for('goal.index'))
        except FormError as error:
            flash(str(error), 'error')

    return render_template('goal/edit.html', goal=goal)


@goal_bp.route('/goals/delete/<int:id>', methods=['POST'])
@login_required
def delete(id):
    lock_user()
    goal = Goal.query.filter_by(id=id, user_id=current_user.id).first_or_404()
    name     = goal.name    # keep the name for the message
    returned = delete_goal(goal)
    db.session.commit()
    flash(f'Goal "{name}" deleted.' + (f' Its {money(returned)} is available again.' if returned > 0 else ''), 'success')
    return redirect(url_for('goal.index'))