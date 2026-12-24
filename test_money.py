# test_money.py
# Automatic checks of the money calculations.
# Run it before every update:   python test_money.py
#
# It uses a temporary database in memory, so your real data is never touched.

import os
import unittest

# These must be set BEFORE importing the app, so .env cannot replace them
os.environ['DATABASE_URL'] = 'sqlite://'
os.environ['SECRET_KEY']   = 'only-for-tests'

from datetime import date, datetime, time, timedelta

from app import create_app, db
from app.models import Budget, Expense, Goal, Income, RecurringItem, Subscription, User
from app.services import money
from app.services.entries import suggest_category
from app.services.forms import FormError, read_amount, today
from app.services.health_score import compute_health_score
from app.services.recurring import add_due_items, get_reminders, next_occurrence


class MoneyTest(unittest.TestCase):

    def setUp(self):
        """Before each test: an empty database with one user."""
        self.context = create_app().app_context()
        self.context.push()
        db.create_all()
        self.day  = today()
        self.user = User(username='test', email='test@test.co', password_hash='x',
                         created_at=datetime.combine(self.day, time(12)))    # account created today
        db.session.add(self.user)
        db.session.commit()

    def tearDown(self):
        """After each test: throw everything away."""
        db.session.remove()
        db.drop_all()
        self.context.pop()

    # ── Shortcuts ─────────────────────────────────────────

    def add(self, *rows):
        """Save rows that belong to the test user."""
        for row in rows:
            row.user_id = self.user.id
            db.session.add(row)
        db.session.commit()
        return rows[0]

    def income(self, amount, day=None):
        return self.add(Income(source='Pay', amount=amount, date=day or self.day))

    def expense(self, amount, text=None, day=None, category='Food'):
        return self.add(Expense(category=category, amount_actual=amount, description=text, date=day or self.day))

    def goal(self, name, target, months):
        """Goal whose deadline is in "months" months, counting this one."""
        deadline = self.day.replace(day=28)
        for _ in range(months - 1):
            deadline = (deadline + timedelta(days=10)).replace(day=28)
        return self.add(Goal(name=name, target_amount=target, saved_amount=0,
                             target_months=months, deadline=deadline, achieved=False))

    def summary(self):
        return money.get_monthly_summary(self.user.id)

    # ── Available money and goals ─────────────────────────

    def test_available_money(self):
        self.income(2000)
        self.expense(1375)
        self.add(Subscription(name='Spotify', amount=12, billing='monthly', active=True))
        self.assertEqual(self.summary()['available'], 613)

    def test_money_is_only_used_once(self):
        self.income(613)
        money.send_to_goal(self.goal('Trip', 3000, 6), 613)
        db.session.commit()
        self.assertEqual(self.summary()['available'], 0)
        self.income(500)
        self.assertEqual(self.summary()['available'], 500)

    def test_goal_stops_at_target(self):
        goal = self.goal('Small', 100, 1)
        self.assertEqual(money.send_to_goal(goal, 1000), 100)
        self.assertTrue(goal.achieved)

    def test_two_goals_never_share_the_same_money(self):
        self.income(190)
        self.goal('PC', 1000, 4)
        self.goal('Car', 20000, 13)
        pc, car = self.summary()['goal_plans']
        self.assertEqual((pc['needed'], pc['suggested'], pc['short']), (250, 190, 60))
        self.assertEqual((car['needed'], car['suggested']), (1538.47, 0))

    def test_taking_money_out(self):
        self.income(300)
        goal = self.goal('PC', 1000, 4)
        money.send_to_goal(goal, 200)
        money.take_from_goal(goal, 50)
        db.session.commit()
        self.assertEqual((goal.saved_amount, self.summary()['available']), (150, 150))

    def test_deleting_a_goal_gives_the_money_back(self):
        self.income(300)
        goal = self.goal('PC', 1000, 4)
        money.send_to_goal(goal, 200)
        db.session.commit()
        money.delete_goal(goal)
        db.session.commit()
        self.assertEqual(self.summary()['available'], 300)

    # ── Subscriptions and refunds ─────────────────────────

    def test_logged_subscription_counts_once(self):
        self.income(100)
        self.add(Subscription(name='Netflix', amount=20, billing='monthly', active=True))
        self.assertEqual(self.summary()['available'], 80)
        self.expense(22.60, 'NETFLIX.COM')
        self.assertEqual(self.summary()['available'], 77.40)

    def test_yearly_subscription_paid_months_ago(self):
        self.add(Subscription(name='Gym', amount=1200, billing='yearly', active=True))
        self.assertEqual(self.summary()['sub_due'], 100)
        self.expense(1200, 'Gym', day=money.previous_month(self.day))
        self.assertEqual(self.summary()['sub_due'], 0)

    def test_refund_lowers_the_category(self):
        self.expense(80)
        self.expense(-30)
        self.assertEqual(self.summary()['by_category']['Food'], 50)

    # ── Balance and earlier months ────────────────────────

    def test_balance_matches_the_bank(self):
        self.income(300)
        self.expense(110)
        money.set_balance(self.user, 850)
        db.session.commit()
        self.assertEqual(self.summary()['available'], 850)
        self.expense(50)
        self.assertEqual(self.summary()['available'], 800)

    def test_unused_money_moves_to_the_next_month(self):
        last = money.previous_month(self.day)
        self.user.balance_date, self.user.current_balance = last, 100
        self.income(1000, last)
        self.expense(400, day=last)
        self.assertEqual(self.summary()['brought_forward'], 700)

    # ── Safe to spend ─────────────────────────────────────

    def test_safe_to_spend(self):
        self.income(1000)
        payday, phone, rent = (self.day + timedelta(days=n) for n in (10, 3, 12))
        self.add(
            RecurringItem(kind='income', name='Pay', amount=600, frequency='biweekly', day=payday.day,
                          next_date=payday, active=True),
            RecurringItem(kind='bill', name='Phone', amount=60, category='Utilities', frequency='monthly', day=phone.day,
                          next_date=phone, active=True),
            # Due after payday, so it does not count yet
            RecurringItem(kind='bill', name='Rent', amount=700, category='Housing', frequency='monthly', day=rent.day,
                          next_date=rent, active=True))
        result = self.summary()
        self.assertEqual((result['days_left'], result['bills_total']), (10, 60))
        self.assertEqual(result['safe_daily'], 94)

    def test_safe_to_spend_is_never_negative(self):
        self.expense(500)
        self.assertEqual(self.summary()['safe_daily'], 0)

    # ── Automatic pay and bills ───────────────────────────

    def test_dates(self):
        self.assertEqual(next_occurrence(date(2027, 1, 31), 'monthly', 31), date(2027, 2, 28))
        self.assertEqual(next_occurrence(date(2027, 2, 28), 'monthly', 31), date(2027, 3, 31))
        self.assertEqual(next_occurrence(date(2026, 12, 31), 'twice_monthly', 15), date(2027, 1, 15))
        self.assertEqual(next_occurrence(date(2027, 1, 15), 'twice_monthly', 15), date(2027, 1, 31))
        self.assertEqual(next_occurrence(date(2026, 12, 24), 'biweekly', 24), date(2027, 1, 7))

    def test_missed_pay_is_added_once(self):
        item = self.add(RecurringItem(kind='income', name='Pay', amount=600, frequency='weekly', day=1,
                                      next_date=self.day - timedelta(days=14), active=True))
        self.assertEqual(add_due_items(self.user.id), 3)    # 14 days ago, 7 days ago and today
        self.assertEqual(add_due_items(self.user.id), 0)
        self.assertEqual(item.next_date, self.day + timedelta(days=7))

    def test_changing_one_pay_keeps_the_next_ones(self):
        item = self.add(RecurringItem(kind='income', name='Pay', amount=600, frequency='biweekly', day=self.day.day,
                                      next_date=self.day, active=True))
        add_due_items(self.user.id)
        self.assertEqual(get_reminders(self.user.id)[0]['period'], 'for these 2 weeks')
        pay = Income.query.one()
        pay.amount = 450    # fewer hours this time
        db.session.commit()
        self.assertEqual((self.summary()['available'], item.amount), (450, 600))

    # ── Budgets and categories ────────────────────────────

    def test_budgets_are_copied_once(self):
        last = money.previous_month(self.day)
        self.add(Budget(category='Food', planned=300, month=last.month, year=last.year))
        money.copy_budgets(self.user.id)
        self.assertEqual(self.summary()['budget_by_category'], {'Food': 300})
        # A budget removed by the user must not come back
        Budget.query.filter_by(month=self.day.month, year=self.day.year).delete()
        db.session.commit()
        money.copy_budgets(self.user.id)
        self.assertEqual(self.summary()['budget_by_category'], {})

    def test_category_suggestions(self):
        self.assertEqual(suggest_category(self.user.id, 'Tim Hortons'), 'Food')
        self.assertIsNone(suggest_category(self.user.id, 'Las Vegas'))
        # What the user chose before wins over the list
        self.expense(5, 'Tim Hortons gift card', category='Other')
        self.assertEqual(suggest_category(self.user.id, 'tim hortons'), 'Other')

    # ── Score and forms ───────────────────────────────────

    def test_one_overspent_budget_lowers_the_score(self):
        self.income(2000)
        self.add(Budget(category='Food', planned=100, month=self.day.month, year=self.day.year),
                 Budget(category='Housing', planned=1000, month=self.day.month, year=self.day.year))
        before = compute_health_score(self.user.id)['score']
        self.expense(500)
        self.assertLess(compute_health_score(self.user.id)['score'], before)

    def test_bad_amounts_are_refused(self):
        for text in ('', 'abc', '-5', '0', 'nan', 'inf', '1e99'):
            with self.assertRaises(FormError):
                read_amount({'amount': text}, 'amount')


if __name__ == '__main__':
    unittest.main()