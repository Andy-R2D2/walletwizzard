# app/routes/allocation.py
# Allocation is now part of the Goals page.
# This keeps old links and bookmarks working by sending them there.

from flask import Blueprint, redirect, url_for
from flask_login import login_required

allocation_bp = Blueprint('allocation', __name__)


@allocation_bp.route('/allocation')
@login_required
def index():
    return redirect(url_for('goal.index'))