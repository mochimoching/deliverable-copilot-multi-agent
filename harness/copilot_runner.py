"""Copilot CLI 呼び出し担当（ハーネス）。

`copilot --agent <役割> --model <固定モデル> --output-format json` を
新規プロセスで実行し（プロンプトは標準入力で渡す）、JSONL イベント列から
最終応答テキスト・usage
（credits / tokens）・変更ファイル・成否を分離して返す。

credits は session.usage_checkpoint イベントの totalNanoAiu / 1e9。
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass, field


@dataclass
class CallResult:
    ok: bool
    text: str = ""
    credits: float = 0.0
    tokens: dict = field(default_factory=dict)
    seconds: float = 0.0
    exit_code: int | None = None
    files_modified: list = field(default_factory=list)
    error: str = ""
    fatal: bool = False  # 認証エラー・レート制限など、全体を止めるべき失敗
    raw_events: int = 0
    # #51：サービス共通のコスト。単位は unit（"credits" または "usd"）。
    # credits は Copilot の credits だけを入れる（Claude Code では 0 のまま）。
    # 集計・表示は cost と unit を使い、単位の違う値を混ぜない。
    cost: float = 0.0
    unit: str = "credits"
    model: str = ""            # 応答から分かった実際のモデル名（分かる場合）
    fatal_kind: str = ""       # "auth" / "rate_limit" / "not_found"（fatal の分類）
    permission_denials: list = field(default_factory=list)


FATAL_KEYWORDS = (
    "rate limit", "rate_limit", "too many requests", "429",
    "unauthorized", "401", "not logged in", "login required",
    "authentication", "session expired", "quota exceeded",
)


RATE_LIMIT_KEYWORDS = ("rate limit", "rate_limit", "too many requests", "429",
                       "quota exceeded", "usage limit", "limit reached")


def classify_fatal(blob: str) -> str:
    """fatal の分類（事前確認の案内文を出し分けるため）。"""
    low = (blob or "").lower()
    if any(k in low for k in RATE_LIMIT_KEYWORDS):
        return "rate_limit"
    return "auth"


def _find_tokens(node, acc):
    """usage_checkpoint の data 内から tokenDetails / usage を再帰的に拾う。"""
    if isinstance(node, dict):
        td = node.get("tokenDetails")
        if isinstance(td, dict):
            for kind, v in td.items():
                if isinstance(v, dict) and "tokenCount" in v:
                    acc[kind] = acc.get(kind, 0) + int(v["tokenCount"])
        for key in ("inputTokens", "outputTokens", "cacheReadTokens",
                    "cacheWriteTokens", "reasoningTokens"):
            if key in node and isinstance(node[key], int):
                acc[key] = max(acc.get(key, 0), node[key])
        for v in node.values():
            _find_tokens(v, acc)
    elif isinstance(node, list):
        for v in node:
            _find_tokens(v, acc)


def parse_jsonl(stdout: str) -> dict:
    """JSONL 文字列を解析し、最終応答・usage・変更ファイルを抽出する。"""
    final_text = ""
    credits = 0.0
    tokens: dict = {}
    files_modified: list = []
    exit_code = None
    n_events = 0
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        n_events += 1
        etype = ev.get("type", "")
        data = ev.get("data") or {}
        if etype == "assistant.message":
            content = data.get("content") or ""
            if content.strip():
                final_text = content
        elif etype == "session.usage_checkpoint":
            nano = data.get("totalNanoAiu")
            if isinstance(nano, (int, float)):
                credits = nano / 1e9
            acc: dict = {}
            _find_tokens(data, acc)
            if acc:
                tokens = acc
        elif etype == "result":
            exit_code = ev.get("exitCode")
            usage = ev.get("usage") or {}
            cc = usage.get("codeChanges") or {}
            files_modified = cc.get("filesModified") or []
    return {
        "text": final_text,
        "credits": credits,
        "tokens": tokens,
        "files_modified": files_modified,
        "exit_code": exit_code,
        "n_events": n_events,
    }


def run_copilot(
    copilot_bin: str,
    prompt: str,
    cwd: str,
    *,
    agent: str | None = None,
    model: str,
    allow_tools: tuple[str, ...] = (),
    deny_tools: tuple[str, ...] = (),
    timeout: int = 900,
    raw_log_path: str | None = None,
) -> CallResult:
    # プロンプトは引数（-p）でなく標準入力で渡す。指示文＋ガイドライン
    # 全文で約11KB・改行や引用符を含むため、Windows で npm シム
    # （copilot.cmd）経由になると cmd.exe のコマンドライン解析で引数が
    # 壊れ、後続オプションまで巻き込まれる（2026-12-26 実測）。stdin
    # パイプは公式サポートの渡し方で、-p 併用時は無視されるため付けない。
    cmd = [
        copilot_bin,
        "--model", model,
        "--output-format", "json",
        "--no-ask-user",
        "--no-auto-update",
    ]
    if agent:
        cmd += ["--agent", agent]
    for rule in allow_tools:
        cmd += ["--allow-tool", rule]
    for rule in deny_tools:
        cmd += ["--deny-tool", rule]

    # 取得用 GITHUB_TOKEN / GH_TOKEN（classic PAT 等）を CLI に渡さない。
    # CLI は環境変数のトークンを保存済みログインより優先し、classic PAT は
    # Copilot 認証に使えず事前確認が失敗するため。親プロセスの環境は変えない
    # （取得側 github_client は従来どおり GITHUB_TOKEN を使う）。
    env = dict(os.environ)
    env.pop("GITHUB_TOKEN", None)
    env.pop("GH_TOKEN", None)

    started = time.time()
    try:
        # encoding 未指定だと日本語 Windows で cp932 復号になり、UTF-8 の
        # 日本語 JSONL で UnicodeDecodeError が credits 消費後に起きうる。
        proc = subprocess.run(
            cmd, cwd=cwd, input=prompt, capture_output=True, text=True,
            encoding="utf-8", errors="replace", env=env, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return CallResult(ok=False, seconds=time.time() - started,
                          error=f"timeout after {timeout}s")
    except OSError as e:  # 実行ファイルが見つからない等
        return CallResult(ok=False, seconds=time.time() - started,
                          error=f"copilot を起動できません（{copilot_bin}）: {e}",
                          fatal=True, fatal_kind="not_found")
    seconds = time.time() - started

    if raw_log_path:
        with open(raw_log_path, "w", encoding="utf-8") as f:
            f.write(proc.stdout)
            if proc.stderr:
                f.write("\n--- STDERR ---\n")
                f.write(proc.stderr)

    parsed = parse_jsonl(proc.stdout)
    exit_code = parsed["exit_code"]
    if exit_code is None:
        exit_code = proc.returncode
    ok = (exit_code == 0)
    error = ""
    fatal = False
    if not ok:
        blob = (proc.stderr or "") + "\n" + (parsed["text"] or "")
        error = (proc.stderr or "").strip()[-500:] or f"exit code {exit_code}"
        low = blob.lower()
        fatal = any(k in low for k in FATAL_KEYWORDS)
    fatal_kind = classify_fatal(blob) if fatal else ""
    return CallResult(
        ok=ok,
        text=parsed["text"],
        credits=parsed["credits"],
        tokens=parsed["tokens"],
        seconds=round(seconds, 1),
        exit_code=exit_code,
        files_modified=parsed["files_modified"],
        error=error,
        fatal=fatal,
        raw_events=parsed["n_events"],
        cost=parsed["credits"],
        unit="credits",
        model=model,
        fatal_kind=fatal_kind,
    )
