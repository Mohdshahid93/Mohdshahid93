
import os


class Config:

    # Security
    SECRET_KEY = os.getenv(
        "SECRET_KEY",
        "CHANGE_THIS_SECRET"
    )

    # Telegram Bot
    BOT_TOKEN = os.getenv("BOT_TOKEN", "")

    BOT_USERNAME = os.getenv(
        "BOT_USERNAME",
        "Privewalletbot"
    )

    WEBHOOK_SECRET = os.getenv(
        "TELEGRAM_WEBHOOK_SECRET",
        ""
    )

    # Application URL
    WEBAPP_URL = os.getenv(
        "WEBAPP_URL",
        "https://mohdshahid93-1.onrender.com"
    )

    APP_URL = WEBAPP_URL

    # Database
    DATABASE_URL = os.getenv(
        "DATABASE_URL",
        "sqlite:///prive.db"
    )

    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace(
            "postgres://",
            "postgresql://",
            1
        )

    if DATABASE_URL.startswith("postgresql://"):
        DATABASE_URL = DATABASE_URL.replace(
            "postgresql://",
            "postgresql+psycopg2://",
            1
        )

    # Supported assets
    ASSETS = [
        "USDT",
        "USDC",
        "BTC",
        "ETH",
        "SOL",
        "TRX",
        "BNB"
    ]

    # Support
    SUPPORT_USERNAME = "privein"

    # Welcome Banner
    WELCOME_IMAGE = (
        "Static/PRIVE_welcome_640x360 (1).png"
    )

    WELCOME_BANNER_PATH = WELCOME_IMAGE
