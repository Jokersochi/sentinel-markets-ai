"""Placeholder `/brief` command handler."""

from bot.services.brief import build_demo_brief


def handle_brief_command() -> str:
    """Return the demo daily brief response."""

    return build_demo_brief()
