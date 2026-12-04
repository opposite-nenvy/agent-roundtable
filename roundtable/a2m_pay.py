"""Alipay Machine Pay (HTTP 402 pay-per-use) integration for Agent Roundtable.

Implements the complete A2M protocol:
1. HTTP 402 + Base64URL `Payment-Needed` header with local RSA2 seller signature.
2. Strict `Payment-Proof` verification via `alipay.aipay.agent.payment.verify`.
3. Transactional SQLite order persistence with idempotent single-generation fulfillment.
4. Fulfillment receipt confirmation via `alipay.aipay.agent.fulfillment.confirm`
   and `Payment-Validation` response header.
"""

from __future__ import annotations

import base64
import json
import os
import re
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

from Crypto.Hash import SHA256
from Crypto.PublicKey import RSA
from Crypto.Signature import pkcs1_15
from alipay.aop.api.AlipayClientConfig import AlipayClientConfig
from alipay.aop.api.DefaultAlipayClient import DefaultAlipayClient
from alipay.aop.api.domain.AlipayAipayAgentFulfillmentConfirmModel import (
    AlipayAipayAgentFulfillmentConfirmModel,
)
from alipay.aop.api.domain.AlipayAipayAgentPaymentVerifyModel import (
    AlipayAipayAgentPaymentVerifyModel,
)
from alipay.aop.api.request.AlipayAipayAgentFulfillmentConfirmRequest import (
    AlipayAipayAgentFulfillmentConfirmRequest,
)
from alipay.aop.api.request.AlipayAipayAgentPaymentVerifyRequest import (
    AlipayAipayAgentPaymentVerifyRequest,
)

from . import DATA_DIR, ROOT_DIR

SANDBOX_GATEWAY = "https://openapi-sandbox.dl.alipaydev.com/gateway.do"
PRODUCTION_GATEWAY = "https://openapi.alipay.com/gateway.do"
SANDBOX_SERVICE_ID = "api_mock_service_id"
SANDBOX_CONFIG_PATH = ROOT_DIR / ".alipay-sandbox.json"
PRODUCTION_ENV_PATH = ROOT_DIR / ".env.production"

DEFAULT_RESOURCE_PATH = "/api/a2m/roundtable/brief"
DEFAULT_GOODS_NAME = "Agent Roundtable API Brief"
DEFAULT_AMOUNT = "0.01"
DEFAULT_PAY_TTL_MINUTES = 30


def _read_dotenv_file(env_path: Path) -> dict[str, str]:
    """Read simple KEY=VALUE pairs from a local production env file without mutating os.environ."""
    if not env_path.is_file() or env_path.is_symlink():
        return {}
    values: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if key:
            values[key] = val
    return values


def _env_first(dotenv: dict[str, str], *names: str) -> str:
    for name in names:
        val = os.environ.get(name)
        if val is not None and val.strip():
            return val.strip()
    for name in names:
        val = dotenv.get(name)
        if val is not None and val.strip():
            return val.strip()
    return ""


@dataclass(frozen=True)
class AlipayA2MConfig:
    mode: str  # "sandbox" | "production"
    app_id: str
    private_key: str  # Raw PKCS#1 base64 string (no PEM headers)
    alipay_public_key: str  # Raw base64 string (no PEM headers)
    gateway: str
    seller_id: str
    service_id: str
    seller_name: str
    source_path: str | None = None

    def is_exact_sandbox_mode(self) -> bool:
        return (
            self.mode == "sandbox"
            and self.gateway == SANDBOX_GATEWAY
            and self.service_id == SANDBOX_SERVICE_ID
        )


def _require_non_empty(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError(f"支付宝按量付费配置缺少有效字段: {field_name}")
    return value.strip()


def load_alipay_a2m_config(
    sandbox_path: Path | None = None,
    prod_env_path: Path | None = None,
) -> AlipayA2MConfig:
    """Load A2M configuration strictly from project sandbox JSON or production env/.env.production.

    Never falls back to placeholder values, cwd lookups, or production keys in sandbox mode.
    """
    dotenv = _read_dotenv_file((prod_env_path or PRODUCTION_ENV_PATH).resolve())
    explicit_mode = _env_first(dotenv, "ALIPAY_A2M_MODE", "AIPAY_MODE").lower()
    env_gateway = _env_first(dotenv, "ALIPAY_GATEWAY", "AIPAY_GATEWAY")
    if explicit_mode == "production" or (not explicit_mode and env_gateway == PRODUCTION_GATEWAY):
        gateway = env_gateway or PRODUCTION_GATEWAY
        if gateway == SANDBOX_GATEWAY:
            raise RuntimeError("生产模式禁止使用沙箱网关")
        service_id = _require_non_empty(
            _env_first(dotenv, "ALIPAY_SERVICE_ID", "AIPAY_SERVICE_ID"),
            "AIPAY_SERVICE_ID / ALIPAY_SERVICE_ID",
        )
        if service_id == SANDBOX_SERVICE_ID:
            raise RuntimeError("生产模式禁止使用沙箱占位 serviceId (api_mock_service_id)")
        private_key = _require_non_empty(
            _env_first(dotenv, "AIPAY_PRIVATE_PKCS_KEY", "ALIPAY_PRIVATE_KEY"),
            "AIPAY_PRIVATE_PKCS_KEY (PKCS#1 格式生产应用私钥)",
        )
        if "需自行配置" in private_key or "BEGIN " in private_key:
            raise RuntimeError("AIPAY_PRIVATE_PKCS_KEY 必须为不带 PEM 头尾的真实 PKCS#1 生产私钥裸串")
        return AlipayA2MConfig(
            mode="production",
            app_id=_require_non_empty(
                _env_first(dotenv, "AIPAY_APP_ID", "ALIPAY_APP_ID"),
                "AIPAY_APP_ID / ALIPAY_APP_ID",
            ),
            private_key=private_key,
            alipay_public_key=_require_non_empty(
                _env_first(dotenv, "AIPAY_ALIPAY_PUBLIC_KEY", "ALIPAY_PUBLIC_KEY"),
                "AIPAY_ALIPAY_PUBLIC_KEY / ALIPAY_PUBLIC_KEY",
            ),
            gateway=gateway,
            seller_id=_require_non_empty(
                _env_first(dotenv, "AIPAY_SELLER_ID", "ALIPAY_SELLER_ID"),
                "AIPAY_SELLER_ID / ALIPAY_SELLER_ID (2088 开头商户号)",
            ),
            service_id=service_id,
            seller_name=_env_first(dotenv, "AIPAY_SELLER_NAME", "ALIPAY_SELLER_NAME") or "Agent Roundtable",
            source_path=str((prod_env_path or PRODUCTION_ENV_PATH).resolve()) if dotenv else None,
        )

    if explicit_mode and explicit_mode != "sandbox":
        raise RuntimeError(f"不支持的 ALIPAY_A2M_MODE 值: {explicit_mode}")

    cfg_path = (sandbox_path or SANDBOX_CONFIG_PATH).resolve()
    if not cfg_path.is_file() or cfg_path.is_symlink():
        raise RuntimeError(f"未找到有效的项目沙箱配置文件: {cfg_path.name}")

    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"读取沙箱配置文件失败: {exc}") from exc

    app_entries = raw.get("appIds") if isinstance(raw, dict) else None
    if not isinstance(app_entries, list) or not app_entries or not isinstance(app_entries[0], dict):
        raise RuntimeError("沙箱配置文件缺少 appIds[0]")
    app_info = app_entries[0]

    sandbox_accounts = raw.get("sandboxAccounts") if isinstance(raw, dict) else None
    partner = sandbox_accounts.get("partner") if isinstance(sandbox_accounts, dict) else None
    if not isinstance(partner, dict):
        raise RuntimeError("沙箱配置文件缺少 sandboxAccounts.partner")

    gateway = env_gateway or SANDBOX_GATEWAY
    if gateway != SANDBOX_GATEWAY:
        raise RuntimeError("沙箱模式必须使用官方沙箱网关")

    # Python (non-Java) SDK strictly uses raw PKCS#1 field `appPrivatePkcsKey`
    return AlipayA2MConfig(
        mode="sandbox",
        app_id=_require_non_empty(app_info.get("appId"), "appIds[0].appId"),
        private_key=_require_non_empty(app_info.get("appPrivatePkcsKey"), "appIds[0].appPrivatePkcsKey"),
        alipay_public_key=_require_non_empty(app_info.get("alipayPublicKey"), "appIds[0].alipayPublicKey"),
        gateway=gateway,
        seller_id=_require_non_empty(partner.get("userId"), "sandboxAccounts.partner.userId"),
        service_id=SANDBOX_SERVICE_ID,
        seller_name=(os.environ.get("ALIPAY_SELLER_NAME") or "Agent Roundtable Sandbox").strip(),
        source_path=str(cfg_path),
    )


def format_alipay_timestamp(dt: datetime | None = None) -> str:
    """Format timestamp as `yyyy-MM-dd HH:mm:ss`."""
    return (dt or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")


def base64url_encode(data: str | bytes) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("utf-8")


def base64url_decode(data: str) -> str:
    cleaned = data.strip()
    padding = 4 - len(cleaned) % 4
    if padding != 4:
        cleaned += "=" * padding
    return base64.urlsafe_b64decode(cleaned).decode("utf-8")


def normalize_amount(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        return None
    text = str(value).strip()
    if not re.fullmatch(r"\d+(?:\.\d{1,2})?", text):
        return None
    return f"{Decimal(text):.2f}"


def amounts_equal(left: Any, right: Any) -> bool:
    left_norm = normalize_amount(left)
    right_norm = normalize_amount(right)
    return left_norm is not None and right_norm is not None and left_norm == right_norm


def is_future(iso_ts: Any) -> bool:
    try:
        return datetime.fromisoformat(str(iso_ts)).timestamp() > time.time()
    except (TypeError, ValueError):
        return False


def generate_seller_signature(params: dict[str, Any], private_key_pkcs1_b64: str) -> str:
    """Generate RSA2 SHA256WithRSA seller signature using lexicographically sorted keys.

    Temporarily decodes raw PKCS#1 Base64 to DER bytes in-memory for pycryptodome
    without mutating or writing back the configured key string.
    """
    sign_parts = []
    for key in sorted(params.keys()):
        val = params[key]
        if val is not None and val != "":
            sign_parts.append(f"{key}={val}")
    sign_string = "&".join(sign_parts)

    key_der = base64.b64decode(private_key_pkcs1_b64, validate=True)
    rsa_key = RSA.import_key(key_der)
    digest = SHA256.new(sign_string.encode("utf-8"))
    signature = pkcs1_15.new(rsa_key).sign(digest)
    return base64.b64encode(signature).decode("utf-8")


class SQLiteOrderRepository:
    """Transactional SQLite persistence for A2M orders and idempotent fulfillment."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = (db_path or (DATA_DIR / "a2m_orders.db")).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS a2m_orders (
                        out_trade_no   TEXT PRIMARY KEY,
                        trade_no       TEXT UNIQUE,
                        amount         TEXT NOT NULL,
                        currency       TEXT NOT NULL,
                        resource_id    TEXT NOT NULL,
                        goods_name     TEXT NOT NULL,
                        pay_before     TEXT NOT NULL,
                        order_status   TEXT NOT NULL,
                        fulfill_status TEXT NOT NULL,
                        service_result TEXT,
                        created_at     TEXT NOT NULL,
                        updated_at     TEXT NOT NULL
                    )
                    """
                )
            finally:
                conn.close()

    @staticmethod
    def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    def create_pending(self, order: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc).astimezone().isoformat()
        amount = normalize_amount(order.get("amount"))
        if not amount:
            raise ValueError("订单金额格式非法")
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    """
                    INSERT INTO a2m_orders (
                        out_trade_no, trade_no, amount, currency, resource_id,
                        goods_name, pay_before, order_status, fulfill_status,
                        service_result, created_at, updated_at
                    ) VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)
                    """,
                    (
                        str(order["out_trade_no"]),
                        amount,
                        str(order["currency"]),
                        str(order["resource_id"]),
                        str(order["goods_name"]),
                        str(order["pay_before"]),
                        str(order.get("order_status", "PENDING_PAYMENT")),
                        str(order.get("fulfill_status", "UNFULFILLED")),
                        now,
                        now,
                    ),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()

    def find_by_out_trade_no(self, out_trade_no: str) -> dict[str, Any] | None:
        if not out_trade_no:
            return None
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT * FROM a2m_orders WHERE out_trade_no = ?",
                    (out_trade_no,),
                ).fetchone()
                return self._row_to_dict(row)
            finally:
                conn.close()

    def find_by_trade_no(self, trade_no: str) -> dict[str, Any] | None:
        if not trade_no:
            return None
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT * FROM a2m_orders WHERE trade_no = ?",
                    (trade_no,),
                ).fetchone()
                return self._row_to_dict(row)
            finally:
                conn.close()

    def prepare_fulfillment(self, params: dict[str, Any]) -> dict[str, Any]:
        """Atomically validate order, prevent duplicate trade_no replay, and generate resource once."""
        out_trade_no = str(params["out_trade_no"])
        trade_no = str(params["trade_no"])
        expected_amount = normalize_amount(params["expected_amount"])
        expected_resource_id = str(params["expected_resource_id"])
        create_resource: Callable[[], str] = params["create_resource"]

        if not out_trade_no or not trade_no or not expected_amount or not expected_resource_id:
            return {"state": "REJECTED", "reason": "missing_required_fields"}

        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")

                # Reject if this trade_no is already bound to a different out_trade_no
                conflict = conn.execute(
                    "SELECT out_trade_no FROM a2m_orders WHERE trade_no = ? AND out_trade_no != ?",
                    (trade_no, out_trade_no),
                ).fetchone()
                if conflict is not None:
                    conn.execute("ROLLBACK")
                    return {"state": "REJECTED", "reason": "trade_no_reused_on_other_order"}

                row = conn.execute(
                    "SELECT * FROM a2m_orders WHERE out_trade_no = ?",
                    (out_trade_no,),
                ).fetchone()
                if row is None:
                    conn.execute("ROLLBACK")
                    return {"state": "REJECTED", "reason": "order_not_found"}

                order = dict(row)
                if (
                    order["currency"] != "CNY"
                    or not amounts_equal(order["amount"], expected_amount)
                    or order["resource_id"] != expected_resource_id
                ):
                    conn.execute("ROLLBACK")
                    return {"state": "REJECTED", "reason": "order_mismatch"}

                if order["order_status"] not in ("PENDING_PAYMENT", "PAID"):
                    conn.execute("ROLLBACK")
                    return {"state": "REJECTED", "reason": "order_status_invalid"}

                existing_trade_no = order.get("trade_no")
                if existing_trade_no and existing_trade_no != trade_no:
                    conn.execute("ROLLBACK")
                    return {"state": "REJECTED", "reason": "order_bound_to_other_trade_no"}

                fulfill_status = order["fulfill_status"]
                if fulfill_status == "FULFILLED":
                    conn.execute("COMMIT")
                    return {
                        "state": "FULFILLED",
                        "service_result": order["service_result"],
                    }

                if fulfill_status == "PENDING_CONFIRM":
                    conn.execute("COMMIT")
                    return {
                        "state": "PENDING_CONFIRM",
                        "service_result": order["service_result"],
                    }

                if fulfill_status != "UNFULFILLED":
                    conn.execute("ROLLBACK")
                    return {"state": "REJECTED", "reason": "fulfill_status_invalid"}

                if not is_future(order["pay_before"]):
                    conn.execute("ROLLBACK")
                    return {"state": "REJECTED", "reason": "order_expired"}

                service_result = create_resource()
                if not isinstance(service_result, str) or not service_result.strip():
                    conn.execute("ROLLBACK")
                    raise RuntimeError("业务资源生成结果为空")

                now = datetime.now(timezone.utc).astimezone().isoformat()
                conn.execute(
                    """
                    UPDATE a2m_orders
                    SET trade_no = ?, order_status = 'PAID', fulfill_status = 'PENDING_CONFIRM',
                        service_result = ?, updated_at = ?
                    WHERE out_trade_no = ? AND fulfill_status = 'UNFULFILLED'
                    """,
                    (trade_no, service_result, now, out_trade_no),
                )
                conn.execute("COMMIT")
                return {
                    "state": "PENDING_CONFIRM",
                    "service_result": service_result,
                }
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            finally:
                conn.close()

    def mark_fulfilled(self, out_trade_no: str, trade_no: str) -> None:
        now = datetime.now(timezone.utc).astimezone().isoformat()
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                cursor = conn.execute(
                    """
                    UPDATE a2m_orders
                    SET fulfill_status = 'FULFILLED', order_status = 'PAID', updated_at = ?
                    WHERE out_trade_no = ? AND trade_no = ? AND fulfill_status IN ('PENDING_CONFIRM', 'FULFILLED')
                    """,
                    (now, out_trade_no, trade_no),
                )
                if cursor.rowcount == 0:
                    raise RuntimeError("未能更新订单为已履约状态")
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()


class AlipayA2MService:
    """Stateless protocol handler bound to a persistent SQLiteOrderRepository."""

    def __init__(
        self,
        repository: SQLiteOrderRepository | None = None,
        config_loader: Callable[[], AlipayA2MConfig] = load_alipay_a2m_config,
    ) -> None:
        self.repository = repository or SQLiteOrderRepository()
        self._config_loader = config_loader

    def _build_client(self, cfg: AlipayA2MConfig) -> DefaultAlipayClient:
        client_cfg = AlipayClientConfig()
        client_cfg.server_url = cfg.gateway
        client_cfg.app_id = cfg.app_id
        client_cfg.app_private_key = cfg.private_key
        client_cfg.alipay_public_key = cfg.alipay_public_key
        client_cfg.charset = "utf-8"
        client_cfg.sign_type = "RSA2"
        return DefaultAlipayClient(alipay_client_config=client_cfg)

    def create_payment_required_response(
        self,
        resource_path: str = DEFAULT_RESOURCE_PATH,
        amount: str = DEFAULT_AMOUNT,
        goods_name: str = DEFAULT_GOODS_NAME,
    ) -> tuple[int, dict[str, Any], dict[str, str]]:
        cfg = self._config_loader()
        norm_amount = normalize_amount(amount)
        if not norm_amount:
            raise ValueError("收费金额格式无效")

        out_trade_no = f"A2M_{int(time.time() * 1000)}_{uuid.uuid4().hex[:12]}"
        currency = "CNY"
        pay_before = (
            datetime.now(timezone.utc).astimezone() + timedelta(minutes=DEFAULT_PAY_TTL_MINUTES)
        ).isoformat()

        seller_signature = generate_seller_signature(
            {
                "amount": norm_amount,
                "currency": currency,
                "goods_name": goods_name,
                "out_trade_no": out_trade_no,
                "pay_before": pay_before,
                "resource_id": resource_path,
                "seller_id": cfg.seller_id,
                "service_id": cfg.service_id,
            },
            cfg.private_key,
        )

        self.repository.create_pending(
            {
                "out_trade_no": out_trade_no,
                "amount": norm_amount,
                "currency": currency,
                "resource_id": resource_path,
                "goods_name": goods_name,
                "pay_before": pay_before,
                "order_status": "PENDING_PAYMENT",
                "fulfill_status": "UNFULFILLED",
            }
        )

        payment_needed = {
            "protocol": {
                "out_trade_no": out_trade_no,
                "amount": norm_amount,
                "currency": currency,
                "resource_id": resource_path,
                "pay_before": pay_before,
                "seller_signature": seller_signature,
                "seller_sign_type": "RSA2",
                "seller_unique_id": cfg.seller_id,
            },
            "method": {
                "seller_name": cfg.seller_name,
                "seller_id": cfg.seller_id,
                "seller_app_id": cfg.app_id,
                "goods_name": goods_name,
                "seller_unique_id_key": "seller_id",
                "service_id": cfg.service_id,
            },
        }
        encoded_header = base64url_encode(json.dumps(payment_needed, ensure_ascii=False))
        body = {
            "code": "Payment-Needed",
            "message": "请完成支付宝按量付费后携带 Payment-Proof 重试",
            "out_trade_no": out_trade_no,
            "amount": norm_amount,
            "currency": currency,
            "goods_name": goods_name,
            "resource_id": resource_path,
        }
        return 402, body, {"Payment-Needed": encoded_header}

    def _verify_payment_proof_with_alipay(
        self,
        cfg: AlipayA2MConfig,
        payment_proof_value: str,
        trade_no: str,
        client_session: str | None = None,
    ) -> dict[str, Any]:
        client = self._build_client(cfg)
        req = AlipayAipayAgentPaymentVerifyRequest()
        model = AlipayAipayAgentPaymentVerifyModel()
        model.payment_proof = payment_proof_value
        model.trade_no = trade_no
        if client_session:
            model.client_session = client_session
        req.biz_model = model

        raw_content = client.execute(req)
        parsed = json.loads(raw_content) if isinstance(raw_content, str) else {}
        if not isinstance(parsed, dict):
            return {}
        return parsed.get("alipay_aipay_agent_payment_verify_response", parsed)

    def _send_fulfillment_confirm(self, cfg: AlipayA2MConfig, trade_no: str) -> bool:
        if not trade_no:
            return False
        try:
            client = self._build_client(cfg)
            req = AlipayAipayAgentFulfillmentConfirmRequest()
            model = AlipayAipayAgentFulfillmentConfirmModel()
            model.trade_no = trade_no
            req.biz_model = model
            raw_content = client.execute(req)
            parsed = json.loads(raw_content) if isinstance(raw_content, str) else {}
            if not isinstance(parsed, dict):
                return False
            resp_data = parsed.get("alipay_aipay_agent_fulfillment_confirm_response", parsed)
            return resp_data.get("code") == "10000"
        except Exception:
            return False

    @staticmethod
    def _build_success_response(
        trade_no: str,
        out_trade_no: str,
        resource_id: str,
        service_result: str,
        already_fulfilled: bool,
    ) -> tuple[int, dict[str, Any], dict[str, str]]:
        payment_validation = base64url_encode(
            json.dumps(
                {
                    "trade_no": trade_no,
                    "out_trade_no": out_trade_no,
                    "validated": True,
                    "resource_id": resource_id,
                },
                ensure_ascii=False,
            )
        )
        return (
            200,
            {
                "resource_id": resource_id,
                "content": service_result,
                "trade_no": trade_no,
                "out_trade_no": out_trade_no,
                "already_fulfilled": already_fulfilled,
                "fulfillment_confirmed": True,
            },
            {"Payment-Validation": payment_validation},
        )

    def handle_request(
        self,
        payment_proof_header: str | None,
        resource_factory: Callable[[str], str],
        resource_path: str = DEFAULT_RESOURCE_PATH,
        amount: str = DEFAULT_AMOUNT,
        goods_name: str = DEFAULT_GOODS_NAME,
    ) -> tuple[int, dict[str, Any], dict[str, str]]:
        """Process an A2M protected API call (402 challenge or proof verification + delivery)."""
        if not payment_proof_header or not payment_proof_header.strip():
            return self.create_payment_required_response(
                resource_path=resource_path, amount=amount, goods_name=goods_name
            )

        # 1. Decode Payment-Proof header
        try:
            proof_json = json.loads(base64url_decode(payment_proof_header))
            protocol = proof_json.get("protocol") if isinstance(proof_json, dict) else None
            method = proof_json.get("method") if isinstance(proof_json, dict) else {}
            payment_proof_value = protocol.get("payment_proof") if isinstance(protocol, dict) else None
            trade_no = protocol.get("trade_no") if isinstance(protocol, dict) else None
            client_session = method.get("client_session") if isinstance(method, dict) else None
            if (
                not isinstance(payment_proof_value, str)
                or not payment_proof_value.strip()
                or not isinstance(trade_no, str)
                or not trade_no.strip()
            ):
                return self.create_payment_required_response(
                    resource_path=resource_path, amount=amount, goods_name=goods_name
                )
            payment_proof_value = payment_proof_value.strip()
            trade_no = trade_no.strip()
            client_session = client_session.strip() if isinstance(client_session, str) and client_session.strip() else None
        except Exception:
            return self.create_payment_required_response(
                resource_path=resource_path, amount=amount, goods_name=goods_name
            )

        # 2. Call Alipay payment.verify
        cfg = self._config_loader()
        resp_data = self._verify_payment_proof_with_alipay(
            cfg, payment_proof_value, trade_no, client_session
        )
        if not isinstance(resp_data, dict) or resp_data.get("code") != "10000":
            return self.create_payment_required_response(
                resource_path=resource_path, amount=amount, goods_name=goods_name
            )

        returned_trade_no = resp_data.get("trade_no") or resp_data.get("tradeNo") or ""
        verify_out_trade_no = resp_data.get("out_trade_no") or resp_data.get("outTradeNo") or ""
        returned_amount = resp_data.get("amount")
        returned_resource_id = resp_data.get("resource_id") or resp_data.get("resourceId") or ""
        active = resp_data.get("active")

        order = self.repository.find_by_out_trade_no(verify_out_trade_no) if verify_out_trade_no else None
        sandbox_mode = cfg.is_exact_sandbox_mode()

        verify_trade_no = returned_trade_no or (trade_no if sandbox_mode else "")
        amount_missing = returned_amount is None or returned_amount == ""
        verify_amount = order.get("amount") if (amount_missing and sandbox_mode and order) else returned_amount
        resource_id_verified = returned_resource_id or (
            order.get("resource_id") if (sandbox_mode and order) else ""
        )

        # 3. Strict validation (active, trade_no, out_trade_no, amount, resource_id, order status, pay_before)
        if (
            active is not True
            or not verify_trade_no
            or verify_trade_no != trade_no
            or not verify_out_trade_no
            or not resource_id_verified
            or order is None
        ):
            return self.create_payment_required_response(
                resource_path=resource_path, amount=amount, goods_name=goods_name
            )

        # Ensure trade_no is not already bound to another out_trade_no
        existing_by_trade = self.repository.find_by_trade_no(verify_trade_no)
        if existing_by_trade is not None and existing_by_trade.get("out_trade_no") != verify_out_trade_no:
            return self.create_payment_required_response(
                resource_path=resource_path, amount=amount, goods_name=goods_name
            )

        amount_matches = amounts_equal(order.get("amount"), verify_amount)
        resource_matches = (
            order.get("resource_id") == resource_id_verified
            and resource_id_verified == resource_path
        )
        fulfill_status = order.get("fulfill_status")
        fulfillment_in_progress = fulfill_status in ("PENDING_CONFIRM", "FULFILLED")
        order_usable = (
            order.get("currency") == "CNY"
            and order.get("order_status") in ("PENDING_PAYMENT", "PAID")
            and fulfill_status in ("UNFULFILLED", "PENDING_CONFIRM", "FULFILLED")
            and (fulfillment_in_progress or is_future(order.get("pay_before")))
        )
        if not amount_matches or not resource_matches or not order_usable:
            return self.create_payment_required_response(
                resource_path=resource_path, amount=amount, goods_name=goods_name
            )

        # 4. Atomic idempotent fulfillment preparation
        fulfillment = self.repository.prepare_fulfillment(
            {
                "out_trade_no": verify_out_trade_no,
                "trade_no": verify_trade_no,
                "expected_amount": normalize_amount(verify_amount),
                "expected_resource_id": resource_id_verified,
                "create_resource": lambda: resource_factory(resource_id_verified),
            }
        )
        state = fulfillment.get("state")
        if state == "REJECTED":
            return self.create_payment_required_response(
                resource_path=resource_path, amount=amount, goods_name=goods_name
            )
        service_result = fulfillment.get("service_result")
        if state not in ("PENDING_CONFIRM", "FULFILLED") or not service_result:
            raise RuntimeError("订单履约结果持久化状态异常")

        if state == "FULFILLED":
            return self._build_success_response(
                verify_trade_no, verify_out_trade_no, resource_id_verified, service_result, True
            )

        # 5. Send fulfillment confirmation before marking order FULFILLED
        if not self._send_fulfillment_confirm(cfg, verify_trade_no):
            return (
                502,
                {
                    "code": "FULFILLMENT_CONFIRM_FAILED",
                    "message": "资源已生成并持久化，但履约确认暂未成功，请携带同一 Payment-Proof 重试",
                },
                {},
            )

        self.repository.mark_fulfilled(verify_out_trade_no, verify_trade_no)
        return self._build_success_response(
            verify_trade_no, verify_out_trade_no, resource_id_verified, service_result, False
        )


def build_roundtable_brief_resource(store: Any, cli_specs: dict[str, Any], resource_id: str) -> str:
    """Generate attributable business resource payload for Agent Roundtable paid API."""
    sessions = store.list_sessions()
    return json.dumps(
        {
            "status": "success",
            "service": "agent-roundtable",
            "resource_id": resource_id,
            "supported_cli_count": len(cli_specs),
            "supported_clis": sorted(cli_specs.keys()),
            "session_count": len(sessions),
            "generated_at": datetime.now(timezone.utc).astimezone().isoformat(),
        },
        ensure_ascii=False,
    )
