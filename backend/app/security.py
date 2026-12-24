"""Pseudonymisation HMAC-SHA256 (identique au notebook, §12.3), mots de passe et jetons signés."""
import base64
import hashlib
import hmac
import json
import secrets
import time

from .config import ADMIN_TOKEN_TTL_H, HMAC_SALT, SECRET_KEY, TOKEN_TTL_H

ALIASES = ["Cèdre", "Arganier", "Olivier", "Tilleul", "Atlas", "Thuya", "Romarin", "Lierre", "Fougère", "Saule",
           "Chêne", "Figuier", "Amandier", "Grenadier", "Lavande", "Mousse", "Sauge", "Bouleau", "Érable", "Genêt"]


def pseudonymize_student_id(raw_user_id: str, salt: str = HMAC_SALT) -> str:
    """Reprise exacte de la fonction du notebook : HMAC-SHA256 salé, aucun identifiant brut stocké."""
    clean = raw_user_id.strip().lower().encode("utf-8")
    digest = hmac.new(salt.encode("utf-8"), clean, hashlib.sha256).hexdigest()
    return f"stu_{digest[:16]}"


def alias_for(pseudo_id: str) -> str:
    h = int(hashlib.sha256(pseudo_id.encode()).hexdigest(), 16)
    return f"{ALIASES[h % len(ALIASES)]}-{(h // 7) % 90 + 10}"


def ab_arm(pseudo_id: str) -> str:
    """Affectation A/B déterministe et équilibrée (hash du pseudonyme)."""
    h = hmac.new(SECRET_KEY.encode(), f"ab:{pseudo_id}".encode(), hashlib.sha256).digest()
    return "A" if h[0] % 2 == 0 else "B"


def hash_password(pwd: str, salt: str | None = None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pwd.encode(), bytes.fromhex(salt), 120_000).hex()
    return h, salt


def verify_password(pwd: str, h: str, salt: str) -> bool:
    return hmac.compare_digest(hash_password(pwd, salt)[0], h)


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_token(sub: str, role: str = "student", jti: str | None = None, exp: int | None = None) -> str:
    ttl = ADMIN_TOKEN_TTL_H if role == "admin" else TOKEN_TTL_H
    payload = {"sub": sub, "role": role, "exp": exp or int(time.time()) + ttl * 3600}
    if jti:
        payload["jti"] = jti
    body = _b64(json.dumps(payload).encode())
    sig = _b64(hmac.new(_role_key(role), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


ROLES = ("student", "admin")


def _role_key(role: str) -> bytes:
    """Une clé de signature distincte par espace (dérivée de SECRET_KEY) : un jeton émis par l'espace
    étudiant ne peut pas être vérifié par l'espace administrateur, et inversement."""
    if role not in ROLES:
        raise ValueError(role)
    return hmac.new(SECRET_KEY.encode(), f"learnify-token:{role}".encode(), hashlib.sha256).digest()


def read_token(token: str, role: str | None = None):
    """Vérifie un jeton. Avec `role`, seule la clé de cet espace est acceptée."""
    try:
        body, sig = token.split(".")
        data = json.loads(_unb64(body))
        expected = role or data.get("role")
        if expected not in ROLES or data.get("role") != expected:
            return None
        exp_sig = _b64(hmac.new(_role_key(expected), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, exp_sig):
            return None
        return data if data["exp"] > time.time() else None
    except Exception:
        return None
