"""Local training accounts and room assignment state.

Credentials and session digests live in ignored data/management.json. Room access
tokens are derived from a private secret, so only the assigned account can open
its trading subject after a server restart.
"""

from hashlib import pbkdf2_hmac, sha256
from hmac import compare_digest, new as hmac_new
import json
from pathlib import Path
from secrets import token_bytes, token_urlsafe


class Management:
    def __init__(self, path: Path):
        self.path = path

    def read(self) -> dict:
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            # Existing installations created their first organizer as "admin".
            if not any(a.get("role") == "super_admin" for a in data["accounts"].values()):
                first = next((a for a in data["accounts"].values() if a.get("role") == "admin"), None)
                if first:
                    first["role"] = "super_admin"
                    self.save(data)
            return data
        return {"secret": token_bytes(32).hex(), "accounts": {}, "sessions": {}, "room_id": None}

    def save(self, data: dict) -> None:
        if (self.path.parent / '.assignment-commit' / 'pending.json').exists():
            raise OSError('assignment publication pending; retry after recovery')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        temp.replace(self.path)

    @staticmethod
    def _username(value: object) -> str:
        if not isinstance(value, str) or not 3 <= len(value.strip()) <= 32 or not all(
            char.isascii() and (char.isalnum() or char in "_-." ) for char in value.strip()
        ):
            raise ValueError("账号须为 3–32 位英文字母、数字或 _-.")
        return value.strip().lower()

    @staticmethod
    def _password(value: object) -> str:
        if not isinstance(value, str) or not 8 <= len(value) <= 128:
            raise ValueError("密码须为 8–128 位")
        return value

    def create_account(self, data: dict, username: object, password: object,
                       name: object, role: str, mode: str = "assigned") -> dict:
        record = self._account_record(data, username, password, name, role, mode)
        data["accounts"][record["username"]] = record
        self.save(data)
        return record

    def _account_record(self, data: dict, username: object, password: object,
                        name: object, role: str, mode: str) -> dict:
        username = self._username(username)
        password = self._password(password)
        if username in data["accounts"]:
            raise ValueError("账号已存在")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 30:
            raise ValueError("成员姓名须为 1–30 个字符")
        if mode not in {"assigned", "self"}:
            raise ValueError("未知主体选择权限")
        if role not in {"super_admin", "admin", "member"}:
            raise ValueError("未知账号角色")
        salt = token_bytes(16)
        digest = pbkdf2_hmac("sha256", password.encode(), salt, 260_000)
        record = {"username": username, "name": name.strip(), "role": role,
                  "mode": mode, "seat_id": None, "room_id": None, "enabled": True,
                  "salt": salt.hex(), "password_digest": digest.hex()}
        return record

    def create_members_bulk(self, data: dict, prefix: object, start: object,
                            count: object, name_prefix: object, mode: object) -> list[dict]:
        if not isinstance(prefix, str) or not isinstance(name_prefix, str):
            raise ValueError("请填写账号前缀和姓名前缀")
        prefix, name_prefix = prefix.strip().lower(), name_prefix.strip()
        if not isinstance(start, int) or isinstance(start, bool) or start < 0 or start > 999999:
            raise ValueError("起始序号须为 0–999999")
        if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= 100:
            raise ValueError("每批最多创建 100 个成员")
        if start + count - 1 > 999999:
            raise ValueError("账号序号不能超过 999999")
        if mode not in {"assigned", "self"}:
            raise ValueError("未知主体选择权限")
        width = max(3, len(str(start + count - 1)))
        candidates = [(f"{prefix}{number:0{width}d}", f"{name_prefix}{number:0{width}d}")
                      for number in range(start, start + count)]
        for username, name in candidates:
            self._username(username)
            if username in data["accounts"]:
                raise ValueError(f"账号已存在：{username}")
            if not 1 <= len(name) <= 30:
                raise ValueError("成员姓名须为 1–30 个字符")
        created = []
        for username, name in candidates:
            password = token_urlsafe(12)
            record = self._account_record(data, username, password, name, "member", mode)
            record["room_id"] = data["room_id"]
            data["accounts"][username] = record
            created.append({"username": username, "name": name, "password": password, "mode": mode})
        self.save(data)
        return created

    def login(self, data: dict, username: object, password: object) -> tuple[str, dict]:
        username = self._username(username)
        if not isinstance(password, str):
            raise ValueError("账号或密码错误")
        account = data["accounts"].get(username)
        if account is None or not account.get("enabled", True):
            raise PermissionError("账号或密码错误")
        digest = pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(account["salt"]), 260_000)
        if not compare_digest(digest, bytes.fromhex(account["password_digest"])):
            raise PermissionError("账号或密码错误")
        token = token_urlsafe(32)
        data["sessions"][sha256(token.encode()).hexdigest()] = username
        self.save(data)
        return token, account

    @staticmethod
    def authenticate(data: dict, token: str, admin: bool = False) -> dict:
        username = data["sessions"].get(sha256(token.encode()).hexdigest())
        account = data["accounts"].get(username) if username else None
        if account is None or not account.get("enabled", True) or (admin and account["role"] not in {"admin", "super_admin"}):
            raise PermissionError("请使用有权限的账号登录")
        return account

    @staticmethod
    def public_account(account: dict) -> dict:
        return {key: account.get(key) for key in ("username", "name", "role", "mode", "seat_id", "room_id", "enabled", "portfolio_id")}

    @staticmethod
    def revoke_sessions(data: dict, username: str) -> None:
        data["sessions"] = {digest: owner for digest, owner in data["sessions"].items()
                            if owner != username}

    def reset_password(self, data: dict, account: dict, password: object) -> None:
        password = self._password(password)
        salt = token_bytes(16)
        account["salt"] = salt.hex()
        account["password_digest"] = pbkdf2_hmac("sha256", password.encode(), salt, 260_000).hex()
        account["room_token_nonce"] = token_urlsafe(16)
        self.revoke_sessions(data, account["username"])
        self.save(data)

    @staticmethod
    def room_token(data: dict, room_id: str, username: str) -> str:
        nonce = data["accounts"].get(username, {}).get("room_token_nonce")
        message = f"{room_id}:{username}" + (f":{nonce}" if nonce else "")
        return hmac_new(bytes.fromhex(data["secret"]),
                        message.encode(), "sha256").hexdigest()
