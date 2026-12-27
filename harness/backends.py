"""AI サービス（backend）の定義と、サービスごとの設定・累計の解決（#51）。

backend は "copilot"（既定。GitHub Copilot CLI）と "claude"（Claude Code）。
harness.py と webui.py が共有する。

コストの単位はサービスごとに異なり、混ぜて合計しない：
- copilot: credits（Copilot の usage_checkpoint の totalNanoAiu / 1e9）
- claude:  usd（Claude Code の total_cost_usd。API 料金換算の概算で、
           サブスクリプション認証では実際の請求額ではない）

run-log.jsonl の各行には backend・unit・cost を記録する。backend の無い
既存の行（#51 より前）は copilot・credits の行として扱う。
"""
from __future__ import annotations

import json
import os

BACKENDS = ("copilot", "claude")
DEFAULT_BACKEND = "copilot"
LABELS = {"copilot": "GitHub Copilot", "claude": "Claude Code"}
UNITS = {"copilot": "credits", "claude": "usd"}
UNIT_LABELS = {"credits": "credits", "usd": "USD"}

# 予算ガードのしきい値の config キーと既定値（サービスごと）
BUDGET_KEYS = {
    "copilot": ("budget_warn_credits", "budget_stop_credits"),
    "claude": ("budget_warn_usd", "budget_stop_usd"),
}
BUDGET_DEFAULTS = {
    "copilot": (300.0, 600.0),
    "claude": (15.0, 30.0),
}
# モデル名の config キー（copilot は従来どおり model）
MODEL_KEYS = {"copilot": "model", "claude": "claude_model"}
# 既定モデル（config に無い場合）。claude は明示値を既定にする
# （AI明示・state の記録を実行前に確定させ、Copilot 側と同じ系統の
# モデルにそろえるため）。config で null を指定した場合は CLI 既定に任せ、
# 実際に使われたモデル名は応答（modelUsage）から取る。
MODEL_DEFAULTS = {"copilot": "claude-sonnet-5.5", "claude": "claude-sonnet-5-5"}


class BackendError(ValueError):
    """backend の指定が不正。"""


def validate_backend(value) -> str:
    if not isinstance(value, str) or value not in BACKENDS:
        raise BackendError(
            f"backend は {' / '.join(BACKENDS)} のいずれかを指定してください"
            f"（指定値: {json.dumps(value, ensure_ascii=False)}）")
    return value


def resolve_backend(cfg: dict, cli_value: str | None = None) -> str:
    """実行する backend を決める。CLI 指定 > config の backend > 既定（copilot）。"""
    if cli_value is not None:
        return validate_backend(cli_value)
    configured = cfg.get("backend")
    if configured is None:
        return DEFAULT_BACKEND
    return validate_backend(configured)


def unit_of(backend: str) -> str:
    return UNITS[backend]


def unit_label(backend: str) -> str:
    return UNIT_LABELS[UNITS[backend]]


def model_for(cfg: dict, backend: str) -> str | None:
    """backend のモデル名。claude で null 指定なら None（CLI 既定に任せる）。"""
    key = MODEL_KEYS[backend]
    if key in cfg:
        value = cfg[key]
        return value if isinstance(value, str) and value else None
    return MODEL_DEFAULTS[backend]


def budget_for(cfg: dict, backend: str) -> tuple[float, float]:
    """(warn, stop) をその backend の単位で返す。"""
    wk, sk = BUDGET_KEYS[backend]
    dw, ds = BUDGET_DEFAULTS[backend]
    return float(cfg.get(wk, dw)), float(cfg.get(sk, ds))


def fmt_cost(value: float, backend: str) -> str:
    """表示用。credits は小数2桁、USD は $ 付き小数4桁（1呼び出しが小さいため）。"""
    if UNITS[backend] == "usd":
        return f"${value:.4f}"
    return f"{value:.2f} credits"


# ---------------------------------------------------------------- run-log
def entry_backend(entry: dict) -> str:
    """run-log の行の backend。記録の無い既存行は copilot とみなす。"""
    b = entry.get("backend")
    return b if b in BACKENDS else DEFAULT_BACKEND


def entry_cost(entry: dict) -> float:
    """run-log の行のコスト（その行の backend の単位）。"""
    if "cost" in entry:
        return float(entry.get("cost") or 0.0)
    # 既存行（#51 より前）は credits だけを持つ
    return float(entry.get("credits") or 0.0)


def sum_log(path: str, backend: str, *, item: str | None = None,
            offset: int = 0) -> float:
    """run-log.jsonl のうち backend の行のコストを合計する（単位は backend のもの）。

    item を指定するとその件の行だけ、offset を指定するとその位置以降だけ。
    壊れた行は読み飛ばす。
    """
    total = 0.0
    try:
        with open(path, "rb") as f:
            if offset:
                f.seek(offset)
            for raw in f:
                try:
                    e = json.loads(raw.decode("utf-8", errors="replace"))
                except (json.JSONDecodeError, ValueError):
                    continue
                if not isinstance(e, dict) or entry_backend(e) != backend:
                    continue
                if item is not None and e.get("item") != item:
                    continue
                try:
                    total += entry_cost(e)
                except (TypeError, ValueError):
                    continue
    except OSError:
        pass
    return round(total, 6)


def sum_log_all(path: str, *, offset: int = 0) -> dict:
    """全 backend の合計を {backend: 合計} で返す。"""
    return {b: sum_log(path, b, offset=offset) for b in BACKENDS}


def log_entry_cost_fields(backend: str, cost: float) -> dict:
    """run-log の行に入れるコスト関連の項目。

    copilot の行は従来の credits キーも持つ（既存の読み手との互換）。
    claude の行は credits キーを持たない（単位の混同を防ぐ）。
    """
    unit = UNITS[backend]
    out = {"backend": backend, "unit": unit, "cost": round(cost, 6)}
    if unit == "credits":
        out["credits"] = round(cost, 4)
    else:
        out["cost_usd"] = round(cost, 6)
    return out


# ---------------------------------------------------------------- state
def total_key(backend: str) -> str:
    """state の件の記録で、その backend の合計を持つキー。

    copilot は従来の credits_total、claude は usd_total。
    """
    return f"{UNITS[backend]}_total"


def role_cost_key(backend: str) -> str:
    """state の役割の記録で、その backend の累積コストを持つキー（credits / usd）。"""
    return UNITS[backend]


def agents_dir(repo_root: str, cfg: dict) -> str:
    """役割定義（.agent.md）の置き場所。既定はリポジトリの .github/agents/。"""
    configured = cfg.get("agents_dir")
    if isinstance(configured, str) and configured:
        path = os.path.expanduser(configured)
        if not os.path.isabs(path):
            path = os.path.join(repo_root, path)
        return path
    return os.path.join(repo_root, ".github", "agents")
