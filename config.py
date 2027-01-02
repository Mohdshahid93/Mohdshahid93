import os


class Config:

    SECRET_KEY = os.getenv(
        "SECRET_KEY",
        "CHANGE_THIS_SECRET"
    )

    BOT_TOKEN = os.getenv("BOT_TOKEN", "")

    BOT_USERNAME = os.getenv(
        "BOT_USERNAME",
        "Privewalletbot"
    )

    WEBAPP_URL = os.getenv(
        "WEBAPP_URL",
        "https://mohdshahid93-1.onrender.com"
    )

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

    ASSETS = [
        "USDT",
        "USDC",
        "BTC",
        "ETH",
        "SOL",
        "TRX",
        "BNB"
    ]

    SUPPORT_USERNAME = "privein"

    WELCOME_IMAGE = (
        "Static/PRIVE_welcome_640x360 (1).png"
    )
