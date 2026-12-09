"""Install the private tasks callback on the bot that owns Telegram polling."""
from benka_integrations.tasks_buttons import register_buttons


def register(ctx):
    ctx.register_telegram_handler(register_buttons)
