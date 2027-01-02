from decimal import Decimal
from config import Config
from models import User, WalletBalance


def get_or_create_user(db, tg_id, username=None, first_name=None):
    tg_id_str = str(tg_id)
    user = db.query(User).filter_by(tg_id=tg_id_str).first()
    is_new = user is None

    if is_new:
        user = User(
            tg_id=tg_id_str,
            username=username,
            first_name=first_name,
            account_status="active",
            kyc_status="pending",
        )
        db.add(user)
        db.flush()
    else:
        if username is not None:
            user.username = username
        if first_name is not None:
            user.first_name = first_name

    existing_assets = {
        row.asset
        for row in db.query(WalletBalance).filter_by(tg_id=tg_id_str).all()
    }
    for asset in Config.ASSETS:
        if asset not in existing_assets:
            db.add(WalletBalance(tg_id=tg_id_str, asset=asset, balance=Decimal("0")))

    db.commit()
    db.refresh(user)
    user._is_new = is_new
    return user


def get_balances(db, tg_id):
    tg_id_str = str(tg_id)
    rows = db.query(WalletBalance).filter_by(tg_id=tg_id_str).all()
    balance_map = {asset: "0" for asset in Config.ASSETS}
    for row in rows:
        if row.asset in balance_map:
            val = Decimal(str(row.balance))
            balance_map[row.asset] = format(val.normalize(), "f") if val != 0 else "0"
    return balance_map
