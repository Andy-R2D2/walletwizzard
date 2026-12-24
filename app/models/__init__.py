# Import every model here so Flask-SQLAlchemy knows about all the tables
from app.models.user         import User
from app.models.income       import Income
from app.models.expense      import Expense
from app.models.subscription import Subscription
from app.models.goal         import Goal
from app.models.budget       import Budget
from app.models.ai_usage     import AIUsage, AICache
from app.models.goal_transfer import GoalTransfer
from app.models.recurring_item import RecurringItem