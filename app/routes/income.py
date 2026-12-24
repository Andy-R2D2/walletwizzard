from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user

from app import db
from app.models.income import Income
from app.services.entries import is_double_click, remember_deleted
from app.services.forms import FormError, money, read_amount, read_date, read_text, today

income_bp = Blueprint('income', __name__)


def read_income_form():
    """Read and check the income form. Used by both "add" and "edit"."""
    return {
        'source':      read_text(request.form, 'source', 'Source', 100),
        'amount':      read_amount(request.form, 'amount'),
        'date':        read_date(request.form),
        'description': read_text(request.form, 'description', 'Description', 255, required=False),
    }


@income_bp.route('/income')
@login_required
def index():
    incomes = Income.query.filter_by(user_id=current_user.id).order_by(Income.date.desc()).all()
    total   = sum(i.amount for i in incomes)
    return render_template('income/index.html', incomes=incomes, total=total)


@income_bp.route('/income/add', methods=['GET', 'POST'])
@login_required
def add():
    if request.method == 'POST':
        try:
            income = Income(user_id=current_user.id, **read_income_form())
            if is_double_click(income):
                db.session.rollback()    # release the lock, nothing to save
                flash('This income was already saved.', 'success')
                return redirect(url_for('income.index'))
            db.session.add(income)
            db.session.commit()
            flash(f'Income of {money(income.amount)} added!', 'success')
            return redirect(url_for('income.index'))
        except FormError as error:
            flash(str(error), 'error')

    return render_template('income/add.html', today=today().isoformat())


@income_bp.route('/income/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit(id):
    income = Income.query.filter_by(id=id, user_id=current_user.id).first_or_404()

    if request.method == 'POST':
        try:
            # The whole form is checked before anything is changed
            for field, value in read_income_form().items():
                setattr(income, field, value)
            income.reminder = None    # checked by the user, so the reminder can go
            db.session.commit()
            flash('Income updated.', 'success')
            return redirect(url_for('income.index'))
        except FormError as error:
            flash(str(error), 'error')

    return render_template('income/edit.html', income=income)


@income_bp.route('/income/delete/<int:id>', methods=['POST'])
@login_required
def delete(id):
    income = Income.query.filter_by(id=id, user_id=current_user.id).first_or_404()
    remember_deleted('income', income)    # base.html then shows an "Undo" bar
    db.session.delete(income)
    db.session.commit()
    return redirect(url_for('income.index'))