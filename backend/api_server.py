"""Safe control API for the React trading-bot dashboard.

This API deliberately keeps broker credentials on the backend. Set OANDA/MT5
environment variables before starting the server; never send API keys or
passwords from the browser.
"""

import os
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from config import Config
from live_runner import load_live_state, make_broker, save_live_state


cfg = Config()
cfg.validate()
saved_state = load_live_state(cfg.live_state_path)
AUTH_FILE = Path(__file__).with_name("logs") / "users.json"
app = FastAPI(title="Trading Bot Control API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)

runtime = {
    "broker": None,
    "broker_type": os.environ.get("BROKER_TYPE", "oanda").lower(),
    "environment": os.environ.get("OANDA_ENV", "practice"),
    "paper_trading": saved_state.get("paper_trading", cfg.paper_trading),
    "last_error": None,
    "sessions": {},
}


class BrokerConnectRequest(BaseModel):
    broker: str = Field(pattern="^(oanda|mt5)$")
    environment: str = Field(pattern="^(practice|demo|live)$")


class PaperModeRequest(BaseModel):
    enabled: bool
    confirmation: Optional[str] = None


class AuthRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)


def _read_users() -> dict:
    try:
        return json.loads(AUTH_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _write_users(users: dict) -> None:
    AUTH_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp_path = AUTH_FILE.with_suffix(".tmp")
    temp_path.write_text(json.dumps(users, indent=2), encoding="utf-8")
    temp_path.replace(AUTH_FILE)


def _password_hash(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 210_000).hex()


def _create_session(email: str) -> str:
    token = secrets.token_urlsafe(32)
    runtime["sessions"][token] = {"email": email, "created_at": datetime.now(timezone.utc).isoformat()}
    return token


def get_current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Login required")
    token = authorization.split(" ", 1)[1].strip()
    session = runtime["sessions"].get(token)
    if not session:
        raise HTTPException(status_code=401, detail="Session expired; please log in again")
    return {"email": session["email"]}


def _broker_environment(broker_type: str) -> str:
    if broker_type == "oanda":
        return os.environ.get("OANDA_ENV", "practice")
    return runtime.get("environment", "demo")


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "trading-bot-api"}


@app.post("/api/auth/signup")
def signup(request: AuthRequest):
    email = request.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=400, detail="Enter a valid email address")
    users = _read_users()
    if email in users:
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    salt = secrets.token_bytes(16)
    users[email] = {"salt": salt.hex(), "password_hash": _password_hash(request.password, salt), "created_at": datetime.now(timezone.utc).isoformat()}
    _write_users(users)
    return {"token": _create_session(email), "user": {"email": email}}


@app.post("/api/auth/login")
def login(request: AuthRequest):
    email = request.email.strip().lower()
    user = _read_users().get(email)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    expected = _password_hash(request.password, bytes.fromhex(user["salt"]))
    if not hmac.compare_digest(expected, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return {"token": _create_session(email), "user": {"email": email}}


@app.get("/api/auth/me")
def auth_me(user: dict = Depends(get_current_user)):
    return {"user": user}


@app.post("/api/auth/logout")
def logout(authorization: str | None = Header(default=None)):
    if authorization and authorization.lower().startswith("bearer "):
        runtime["sessions"].pop(authorization.split(" ", 1)[1].strip(), None)
    return {"ok": True}


def _status_payload():
    broker = runtime["broker"]
    account = None
    if broker is not None:
        try:
            summary = broker.get_account_summary()
            account = {
                "balance": float(summary.get("balance", 0)),
                "equity": float(summary.get("NAV", summary.get("equity", 0))),
            }
        except Exception as exc:
            runtime["last_error"] = str(exc)
    return {
        "backend": "online",
        "paper_trading": runtime["paper_trading"],
        "broker": {
            "type": runtime["broker_type"],
            "environment": runtime["environment"],
            "connected": broker is not None,
        },
        "account": account,
        "risk": {
            "risk_per_trade_pct": cfg.risk_per_trade_pct,
            "daily_loss_limit_pct": cfg.daily_loss_limit_pct,
            "max_trades_per_day": cfg.max_trades_per_day,
        },
        "last_error": runtime["last_error"],
    }


@app.get("/api/status")
def status(user: dict = Depends(get_current_user)):
    return _status_payload()


@app.post("/api/broker/connect")
def connect_broker(request: BrokerConnectRequest, user: dict = Depends(get_current_user)):
    if request.broker == "oanda":
        os.environ["BROKER_TYPE"] = "oanda"
        os.environ["OANDA_ENV"] = "practice" if request.environment in {"practice", "demo"} else "live"
    else:
        os.environ["BROKER_TYPE"] = "mt5"
        os.environ["MT5_ENV"] = "practice" if request.environment in {"practice", "demo"} else "live"
    try:
        broker = make_broker()
        broker.get_account_summary()
        runtime["broker"] = broker
        runtime["broker_type"] = request.broker
        runtime["environment"] = request.environment
        runtime["last_error"] = None
        return _status_payload()
    except Exception as exc:
        runtime["broker"] = None
        runtime["last_error"] = str(exc)
        raise HTTPException(status_code=400, detail="Broker connection failed; check backend credentials and broker setup.") from exc


@app.post("/api/bot/paper-mode")
def set_paper_mode(request: PaperModeRequest, user: dict = Depends(get_current_user)):
    if not request.enabled and request.confirmation != "I UNDERSTAND LIVE TRADING":
        raise HTTPException(
            status_code=400,
            detail="Disabling paper mode requires explicit confirmation.",
        )
    runtime["paper_trading"] = request.enabled
    current_state = load_live_state(cfg.live_state_path)
    save_live_state(
        current_state.get("last_signal_time"),
        current_state.get("daily_state"),
        cfg.live_state_path,
        current_state.get("order_state"),
        paper_trading=request.enabled,
    )
    return {"paper_trading": runtime["paper_trading"]}


@app.get("/api/signals")
def signals(user: dict = Depends(get_current_user)):
    return {"signals": [], "message": "Signals appear here when the live runner publishes them."}


@app.get("/api/activity")
def activity(user: dict = Depends(get_current_user)):
    return {"events": []}
