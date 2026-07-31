"""Authentication and linked-rider helpers."""
from __future__ import annotations

import hashlib
import hmac
from typing import Any

from src.runtime.database import query_one


def _hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 150_000).hex()


def authenticate_user(user_id: str, password: str) -> dict[str, Any] | None:
    user = query_one("SELECT * FROM users WHERE UPPER(user_id)=UPPER(?)", (user_id.strip(),))
    if not user:
        return None
    candidate = _hash_password(password, user["password_salt"])
    if not hmac.compare_digest(candidate, user["password_hash"]):
        return None
    return {
        "user_id": user["user_id"],
        "rider_name": user["rider_name"],
        "linked_user_id": user["linked_user_id"],
        "contact_number": user.get("contact_number"),
    }


def get_user(user_id: str) -> dict[str, Any] | None:
    return query_one(
        "SELECT user_id,rider_name,linked_user_id,contact_number FROM users WHERE user_id=?",
        (user_id,),
    )


def get_linked_user(user_id: str) -> dict[str, Any] | None:
    user = get_user(user_id)
    return get_user(user["linked_user_id"]) if user else None
