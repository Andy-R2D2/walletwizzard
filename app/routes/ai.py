# app/routes/ai.py
# Pages and endpoints for the Wizzard bot

from flask import Blueprint, jsonify, render_template, request
from flask_login import current_user, login_required

from app.services.ai_engine import (
    MAX_QUESTION_LENGTH, QUESTION_LIMIT, AIUnavailable,
    ask_wizzard, get_monthly_ai_summary, get_wizzard_tip, questions_left,
)

ai_bp = Blueprint('ai', __name__)

# Messages shown when the AI cannot answer (no technical details for the user)
BUSY_MESSAGE    = 'The Wizzard is busy right now. Please try again in a minute.'
SUMMARY_MESSAGE = 'Your summary is not available right now. Please come back a little later.'
DEFAULT_TIP     = 'Add each expense as soon as you pay. Small amounts are the easiest to forget.'

# Ready-made questions shown as buttons above the chat
SUGGESTED_QUESTIONS = [
    'Why did I spend more this month?',
    'Which budget should I watch?',
    'Can I afford a $100 purchase?',
    'How are my goals doing?',
]


@ai_bp.route('/ai/summary')
@login_required
def summary():
    """Wizzard page: summary, tip and chat."""
    try:
        ai_summary = get_monthly_ai_summary(current_user.id)
    except AIUnavailable:
        ai_summary = SUMMARY_MESSAGE

    try:
        tip = get_wizzard_tip(current_user.id)
    except AIUnavailable:
        tip = DEFAULT_TIP

    return render_template('ai/summary.html',
                           ai_summary=ai_summary,
                           tip=tip,
                           suggestions=SUGGESTED_QUESTIONS,
                           remaining=questions_left(current_user.id),
                           limit=QUESTION_LIMIT,
                           max_length=MAX_QUESTION_LENGTH)


@ai_bp.route('/ai/ask', methods=['POST'])
@login_required
def ask():
    """Called by the chat. Always answers in JSON, even when something is wrong."""
    user_id = current_user.id

    def reply(answer, status=200):
        # Every answer also tells the page how many questions are left
        return jsonify(answer=answer, remaining=questions_left(user_id)), status

    data     = request.get_json(silent=True)
    question = data.get('question') if isinstance(data, dict) else None

    # Check the question before using one of the user's monthly questions
    if not isinstance(question, str) or not question.strip():
        return reply('Please type a question first.', 400)
    if len(question) > MAX_QUESTION_LENGTH:
        return reply(f'Please keep your question under {MAX_QUESTION_LENGTH} characters.', 400)

    try:
        answer = ask_wizzard(user_id, question)
    except AIUnavailable:
        return reply(f'{BUSY_MESSAGE} This question was not counted.', 503)

    if answer is None:
        return reply(f'You have used your {QUESTION_LIMIT} questions for this month. '
                     'They come back on the 1st.', 429)
    return reply(answer)


@ai_bp.route('/ai/tip')
@login_required
def tip():
    """Tip of the day as JSON, loaded by the dashboard."""
    try:
        text = get_wizzard_tip(current_user.id)
    except AIUnavailable:
        text = DEFAULT_TIP
    return jsonify(tip=text)