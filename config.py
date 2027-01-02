import os


class Config:
    BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
    BOT_USERNAME = os.environ.get("BOT_USERNAME", "privewalletbot")
    SECRET_KEY = os.environ.get("SECRET_KEY", "change-me-in-production")
    TELEGRAM_WEBHOOK_SECRET = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
    WEBAPP_URL = os.environ.get("WEBAPP_URL", "https://mohdshahid93-1.onrender.com").rstrip("/")
    DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///prive.db")
    SUPPORT_USERNAME = os.environ.get("SUPPORT_USERNAME", "privein")
    WELCOME_BANNER_PATH = "static/PRIVE_welcome_640x360 (1).png"
    ASSETS = ["USDT", "USDC", "BTC", "ETH", "SOL", "TRX", "BNB"]
