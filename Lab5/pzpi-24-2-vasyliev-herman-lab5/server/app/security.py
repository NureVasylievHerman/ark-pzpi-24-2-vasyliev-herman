from hashlib import pbkdf2_hmac, sha256
from secrets import compare_digest, token_bytes, token_urlsafe

from fastapi import Depends, HTTPException, Request
from fastapi.security import APIKeyHeader, HTTPBasic
from sqlalchemy import select

from . import models as m


def hash_password(password, salt=None):
    salt = salt or token_bytes(16)
    digest = pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return salt.hex() + ":" + digest.hex()


def rotate_key(device):
    key = token_urlsafe(32)
    device.token_hash = sha256(key.encode()).hexdigest()
    return key


class Access:
    def __init__(self, session):
        basic = HTTPBasic(auto_error=False)
        header = APIKeyHeader(name="X-Device-Key", auto_error=False)

        def user(request: Request, credentials=Depends(basic), db=Depends(session)):
            if credentials:
                account = db.scalar(select(m.User).where(m.User.username == credentials.username))
                if account and account.active:
                    salt = bytes.fromhex(account.password_hash.split(":")[0])
                    if compare_digest(hash_password(credentials.password, salt), account.password_hash):
                        request.state.actor = account.username
                        return account
            raise HTTPException(401, "Потрібні чинні облікові дані",
                                headers={"WWW-Authenticate": "Basic"})

        def device(request: Request, key=Depends(header), db=Depends(session)):
            if key:
                digest = sha256(key.encode()).hexdigest()
                row = db.scalar(select(m.Device).where(m.Device.token_hash == digest))
                if row:
                    request.state.actor = f"device:{row.id}"
                    return row
            raise HTTPException(401, "Потрібен ключ пристрою")

        self.user = user
        self.device = device

    def allow(self, *roles):
        def check(user=Depends(self.user)):
            if user.role not in roles:
                raise HTTPException(403, "Бракує прав")
            return user

        return check
