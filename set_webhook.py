import os
import requests


def main():
    bot_token = os.environ["BOT_TOKEN"].strip()
    webapp_url = os.environ["WEBAPP_URL"].rstrip("/").strip()
    secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()

    webhook_url = f"{webapp_url}/webhook"
    payload = {
        "url": webhook_url,
        "allowed_updates": ["message", "edited_message", "callback_query"],
    }
    if secret:
        payload["secret_token"] = secret

    resp = requests.post(
        f"https://api.telegram.org/bot{bot_token}/setWebhook",
        json=payload,
        timeout=20,
    )
    resp.raise_for_status()
    print(resp.json())


if __name__ == "__main__":
    main()
