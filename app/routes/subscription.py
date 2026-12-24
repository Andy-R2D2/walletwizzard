from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user

from app import db
from app.models.subscription import Subscription
from app.services.forms import FormError, read_amount, read_choice, read_text
from app.services.money import monthly_cost

subscription_bp = Blueprint('subscription', __name__)


def read_subscription_form():
    """Read and check the subscription form. Used by both "add" and "edit"."""
    return {
        'name':    read_text(request.form, 'name', 'Name', 100),
        'amount':  read_amount(request.form, 'amount'),
        'billing': read_choice(request.form, 'billing', 'billing cycle', ('monthly', 'yearly')),
    }


@subscription_bp.route('/subscriptions')
@login_required
def index():
    subs   = Subscription.query.filter_by(user_id=current_user.id).order_by(Subscription.created_at.desc()).all()
    active = [s for s in subs if s.active]
    return render_template('subscription/index.html',
                           subs=subs,
                           total=round(sum(monthly_cost(s) for s in active), 2),
                           count_active=len(active))


@subscription_bp.route('/subscriptions/add', methods=['GET', 'POST'])
@login_required
def add():
    if request.method == 'POST':
        try:
            sub = Subscription(user_id=current_user.id, active=True, **read_subscription_form())
            db.session.add(sub)
            db.session.commit()

            # More than 5 is allowed, but the user gets a warning
            count = Subscription.query.filter_by(user_id=current_user.id, active=True).count()
            if count > 5:
                flash(f'{sub.name} added. You now have {count} active subscriptions: consider reviewing them.', 'error')
            else:
                flash(f'{sub.name} added!', 'success')
            return redirect(url_for('subscription.index'))
        except FormError as error:
            flash(str(error), 'error')

    return render_template('subscription/add.html')


@subscription_bp.route('/subscriptions/toggle/<int:id>', methods=['POST'])
@login_required
def toggle(id):
    sub = Subscription.query.filter_by(id=id, user_id=current_user.id).first_or_404()
    sub.active = not sub.active
    db.session.commit()
    status = 'activated' if sub.active else 'paused'
    flash(f'{sub.name} {status}.', 'success')
    return redirect(url_for('subscription.index'))


@subscription_bp.route('/subscriptions/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit(id):
    sub = Subscription.query.filter_by(id=id, user_id=current_user.id).first_or_404()

    if request.method == 'POST':
        try:
            # The whole form is checked before anything is changed
            for field, value in read_subscription_form().items():
                setattr(sub, field, value)
            db.session.commit()
            flash('Subscription updated.', 'success')
            return redirect(url_for('subscription.index'))
        except FormError as error:
            flash(str(error), 'error')

    return render_template('subscription/edit.html', sub=sub)


@subscription_bp.route('/subscriptions/delete/<int:id>', methods=['POST'])
@login_required
def delete(id):
    sub  = Subscription.query.filter_by(id=id, user_id=current_user.id).first_or_404()
    name = sub.name    # keep the name for the message
    db.session.delete(sub)
    db.session.commit()
    flash(f'{name} removed.', 'success')
    return redirect(url_for('subscription.index'))