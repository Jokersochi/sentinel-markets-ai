from bot.handlers.brief import handle_brief_command


def test_handle_brief_command_returns_disclaimer() -> None:
    response = handle_brief_command()

    assert "not investment advice" in response
