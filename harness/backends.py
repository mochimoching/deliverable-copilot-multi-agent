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

# ---------------------------------------------------------------- 設定（#53）
# サービスごとの設定は config の backends.<サービス名> にまとめる：
#   "backends": {"copilot": {"bin", "model", "budget_warn", "budget_stop"},
#                "claude":  {"bin", "model", "budget_warn", "budget_stop",
#                            "role_prompt", "extra_args"}}
# 予算の単位はサービスで決まる（copilot=credits、claude=USD）。
# 解決は項目単位で backends.<サービス>.<項目> > 旧キー（平坦） > 既定値。
# harness / webui はサービス設定を必ずここ（backend_settings ほか）経由で読む。
SETTING_FIELDS = {
    "copilot": ("bin", "model", "budget_warn", "budget_stop"),
    "claude": ("bin", "model", "budget_warn", "budget_stop",
               "role_prompt", "extra_args"),
}
# 後方互換：#53 より前の平坦なキー（項目 → 旧キー）
LEGACY_KEYS = {
    "copilot": {"bin": "copilot_bin", "model": "model",
                "budget_warn": "budget_warn_credits",
                "budget_stop": "budget_stop_credits"},
    "claude": {"bin": "claude_bin", "model": "claude_model",
               "budget_warn": "budget_warn_usd", "budget_stop": "budget_stop_usd",
               "role_prompt": "claude_role_prompt",
               "extra_args": "claude_extra_args"},
}
# 既定値（config に無い場合）。model は明示値を既定にする（AI明示・state の
# 記録を実行前に確定させ、両サービスで同じ系統のモデルにそろえるため）。
# model に null を指定した場合は CLI 既定に任せ、claude では実際に使われた
# モデル名を応答（modelUsage）から取る。
DEFAULTS = {
    "copilot": {"bin": "copilot", "model": "claude-sonnet-5.5",
                "budget_warn": 300.0, "budget_stop": 600.0},
    "claude": {"bin": "claude", "model": "claude-sonnet-5-5",
               "budget_warn": 15.0, "budget_stop": 30.0,
               "role_prompt": "auto", "extra_args": []},
}
ROLE_PROMPT_VALUES = ("auto", "arg", "stdin")


class BackendError(ValueError):
    """backend の指定が不正。"""


class BackendConfigError(ValueError):
    """config のサービス設定（backends / 旧キー）が不正。"""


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


def _js(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def _backends_section(cfg: dict) -> dict:
    """config の backends を検査して返す（無ければ空）。"""
    section = cfg.get("backends")
    if section is None:
        return {}
    if not isinstance(section, dict):
        raise BackendConfigError(
            "config.json の backends はサービス名をキーにしたオブジェクトで"
            f"指定してください（指定値: {_js(section)}）")
    unknown = [k for k in section if k not in BACKENDS]
    if unknown:
        raise BackendConfigError(
            f"config.json の backends に未知のサービス名があります: "
            f"{', '.join(_js(k) for k in unknown)}"
            f"（指定できるのは {' / '.join(BACKENDS)}）")
    for name, sub in section.items():
        if sub is None:
            continue
        if not isinstance(sub, dict):
            raise BackendConfigError(
                f"config.json の backends.{name} はオブジェクトで指定してください"
                f"（指定値: {_js(sub)}）")
        bad = [k for k in sub if k not in SETTING_FIELDS[name]]
        if bad:
            raise BackendConfigError(
                f"config.json の backends.{name} に未知の項目があります: "
                f"{', '.join(_js(k) for k in bad)}"
                f"（指定できるのは {' / '.join(SETTING_FIELDS[name])}）")
    return section


def _check_field(backend: str, field: str, value, where: str):
    """1項目を検査し、実効値にして返す（null・空の扱いは従来の旧キーと同じ）。"""
    default = DEFAULTS[backend][field]
    if field == "bin":
        if value is None or value == "":
            return default
        if not isinstance(value, str):
            raise BackendConfigError(
                f"config.json の {where} は実行ファイル名（文字列）で指定してください"
                f"（指定値: {_js(value)}）")
        return value
    if field == "model":
        if value is None or value == "":
            return None  # CLI 既定に任せる
        if not isinstance(value, str):
            raise BackendConfigError(
                f"config.json の {where} はモデル名（文字列）か null で指定してください"
                f"（指定値: {_js(value)}）")
        return value
    if field in ("budget_warn", "budget_stop"):
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or value != value or value in (float("inf"), float("-inf"))
                or value < 0):
            raise BackendConfigError(
                f"config.json の {where} は 0 以上の数値で指定してください"
                f"（単位 {UNIT_LABELS[UNITS[backend]]}。指定値: {_js(value)}）")
        return value
    if field == "role_prompt":
        if value is None or value == "":
            return default
        if value not in ROLE_PROMPT_VALUES:
            raise BackendConfigError(
                f"config.json の {where} は {' / '.join(ROLE_PROMPT_VALUES)} の"
                f"いずれかを指定してください（指定値: {_js(value)}）")
        return value
    if field == "extra_args":
        if value is None:
            return list(default)
        if not isinstance(value, list) or not all(isinstance(a, str) for a in value):
            raise BackendConfigError(
                f"config.json の {where} は文字列の配列で指定してください"
                f"（指定値: {_js(value)}）")
        return list(value)
    raise KeyError(field)


def backend_settings(cfg: dict, backend: str) -> dict:
    """backend のサービス設定を項目単位で解決して返す。

    優先順位：backends.<backend>.<項目> > 旧キー（LEGACY_KEYS） > 既定値。
    不正な型・値は BackendConfigError。返す値：
      bin（未解決の実行ファイル名）、model（None なら CLI 既定）、
      budget_warn / budget_stop（その backend の単位）、
      claude のみ role_prompt / extra_args。
    """
    validate_backend(backend)
    sub = _backends_section(cfg).get(backend) or {}
    out = {}
    for field in SETTING_FIELDS[backend]:
        legacy = LEGACY_KEYS[backend][field]
        if field in sub:
            value, where = sub[field], f"backends.{backend}.{field}"
        elif legacy in cfg:
            value, where = cfg[legacy], f"{legacy}（旧形式のキー）"
        else:
            out[field] = DEFAULTS[backend][field]
            if isinstance(out[field], list):
                out[field] = list(out[field])
            continue
        out[field] = _check_field(backend, field, value, where)
    return out


def check_config(cfg: dict) -> dict:
    """全サービスの設定を解決・検査する（起動時の検査用）。{backend: 設定}。"""
    return {b: backend_settings(cfg, b) for b in BACKENDS}


def model_for(cfg: dict, backend: str) -> str | None:
    """backend のモデル名。null 指定なら None（CLI 既定に任せる）。"""
    return backend_settings(cfg, backend)["model"]


def bin_for(cfg: dict, backend: str) -> str:
    """backend の実行ファイル名（PATH 解決前の設定値。既定はサービス名）。"""
    return backend_settings(cfg, backend)["bin"]


def budget_for(cfg: dict, backend: str) -> tuple[float, float]:
    """(warn, stop) をその backend の単位で返す。"""
    s = backend_settings(cfg, backend)
    return float(s["budget_warn"]), float(s["budget_stop"])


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
