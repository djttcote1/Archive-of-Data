import sys

from bot.api import TelegramAPI, TelegramAPIError
from settings import load_settings


def main() -> int:
    settings = load_settings()

    if not settings.webhook_url:
        print("Error: WEBHOOK_URL is not set in environment.", file=sys.stderr)
        return 1
    if not settings.webhook_secret:
        print("Error: WEBHOOK_SECRET is not set in environment.", file=sys.stderr)
        return 1

    api = TelegramAPI(bot_token=settings.bot_token)
    try:
        api.set_webhook(
            url=settings.webhook_url,
            secret_token=settings.webhook_secret,
        )
    except TelegramAPIError as exc:
        print(f"Failed to set webhook: {exc}", file=sys.stderr)
        return 1

    print(f"Webhook registered successfully: {settings.webhook_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
