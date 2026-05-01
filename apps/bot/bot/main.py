"""Telegram bot entrypoint placeholder.

The real Telegram runtime is intentionally deferred until token management,
access control, and command contracts are finalized.
"""

from bot.services.brief import build_demo_brief


def main() -> None:
    """Print the demo brief so the skeleton has a runnable entrypoint."""

    print(build_demo_brief())


if __name__ == "__main__":
    main()
