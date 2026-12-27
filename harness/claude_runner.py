"""Claude Code 呼び出し担当（ハーネス。#51）。

`claude -p --output-format json` を新規プロセスで実行し（プロンプトは
標準入力で渡す）、最終の result オブジェクトから応答テキスト・usage
（トークン、total_cost_usd）・成否を取り出して、copilot_runner と同じ
CallResult の形で返す。

コストは CallResult.cost（unit="usd"）に入れ、credits は 0 のままにする
（Copilot の credits と単位を混ぜないため）。total_cost_usd は Claude Code が
出す API 料金換算の概算で、サブスクリプション認証では実際の請求額ではない。

役割定義（.github/agents/<役割>.agent.md）は frontmatter を外した本文を
--append-system-prompt で渡す。frontmatter は CLI に渡さず、tools だけを
ツール許可の上限として使う（name / description / handoffs /
user-invocable 等は Claude Code の -p 実行では意味を持たないため無視）。

ツール許可は Copilot 用のルール（"read" / "write(<パス>)" / deny の
"shell" / "write"）を Claude Code の --allowedTools / --disallowedTools に
変換する。--permission-mode は default（許可リスト外のツールは、対話できない
-p 実行では拒否される）。acceptEdits / bypassPermissions は書き込み先を
許可リストより広げるため使わない。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time

from copilot_runner import CallResult

# 認証エラー（ログインしていない・期限切れ等）
AUTH_KEYWORDS = (
    "invalid api key", "please run /login", "/login", "not logged in",
    "login required", "unauthorized", "authentication_error",
    "authentication failed", "oauth token", "token has expired",
    "session expired", "invalid bearer token",
)
# レート制限・利用上限
RATE_LIMIT_KEYWORDS = (
    "rate limit", "rate_limit", "too many requests",
    "usage limit", "limit reached", "quota exceeded",
    "credit balance is too low",
)

# HTTP ステータスは数値の一部（duration_ms 等）に誤一致しないよう単語境界で見る
AUTH_STATUS_RE = re.compile(r"\b(?:401|403)\b")
RATE_LIMIT_STATUS_RE = re.compile(r"\b429\b")

# Copilot のツール種別 → Claude Code のツール名（convert_tools で使う対応）
#   read   … ファイルの読み取り（Read）
#   search … 検索（Glob / Grep。どちらも読み取り専用）
#   edit   … ファイルの作成・編集（Edit / Write）
# 役割に関係なく常に禁止するツール（シェル・ネットワーク・サブエージェント）
ALWAYS_DENY = ("Bash", "WebFetch", "WebSearch", "Task", "NotebookEdit")
# Copilot の deny ルール → Claude Code のツール名
DENY_MAP = {
    "shell": ("Bash",),
    "write": ("Edit", "Write", "NotebookEdit"),
}
# argv に入れる役割定義の長さの上限（文字数）。Windows の cmd.exe の
# コマンドライン上限は 8191 文字で、他の引数・パスの分を残す
ARGV_ROLE_PROMPT_MAX = 6000


class AgentDefinitionError(Exception):
    """役割定義（.agent.md）が読めない・形式が不正。"""


# ---------------------------------------------------------------- 役割定義
def parse_agent_md(text: str) -> tuple[dict, str]:
    """.agent.md を (frontmatter の主要項目, 本文) に分ける。

    frontmatter は YAML の一部（name / description / tools のリスト）だけを
    標準ライブラリで読む。それ以外のキー（handoffs 等）は読み飛ばす。
    """
    text = text.lstrip("\ufeff")
    lines = text.splitlines()
    meta: dict = {}
    if not lines or lines[0].strip() != "---":
        return meta, text.strip() + "\n"
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        raise AgentDefinitionError("frontmatter の終わり（---）がありません")
    for line in lines[1:end]:
        if line[:1] in (" ", "\t", "-") or ":" not in line:
            continue  # ネストした項目（handoffs の中身等）は読まない
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if key == "tools":
            if value.startswith("[") and value.endswith("]"):
                meta["tools"] = [t.strip().strip("'\"") for t in
                                 value[1:-1].split(",") if t.strip()]
        elif key in ("name", "description"):
            meta[key] = value.strip("'\"")
    body = "\n".join(lines[end + 1:]).strip() + "\n"
    return meta, body


def load_agent(agents_dir: str, role: str) -> tuple[dict, str]:
    path = os.path.join(agents_dir, f"{role}.agent.md")
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        raise AgentDefinitionError(f"役割定義を読めません: {path}（{e}）")
    meta, body = parse_agent_md(text)
    if not body.strip():
        raise AgentDefinitionError(f"役割定義の本文が空です: {path}")
    return meta, body


# ---------------------------------------------------------------- ツール許可
def _write_rule_path(rule_path: str, cwd: str) -> str:
    """Copilot の write(<絶対パス>) のパスを Claude Code の権限ルールのパスにする。

    作業フォルダ（cwd）内なら "./相対パス"（Claude Code の権限ルールでは
    "./" 始まりは起動フォルダ基準）。cwd 外なら "//絶対パス"（"//" 始まりは
    ファイルシステムの絶対パス）。区切りは "/" にそろえる（Windows も同じ）。
    """
    abs_path = os.path.abspath(rule_path)
    abs_cwd = os.path.abspath(cwd)
    try:
        rel = os.path.relpath(abs_path, abs_cwd)
    except ValueError:  # Windows でドライブが違う
        rel = None
    if rel is not None and not rel.startswith(".."):
        return "./" + rel.replace(os.sep, "/")
    p = abs_path.replace("\\", "/")
    if len(p) >= 2 and p[1] == ":":  # C:/x → /c/x（Windows の絶対パス表記）
        p = "/" + p[0].lower() + p[2:]
    return "/" + p if p.startswith("/") else "//" + p


def convert_tools(allow_tools, deny_tools, cwd: str,
                  frontmatter_tools=None) -> tuple[list[str], list[str], list[str]]:
    """Copilot 用のルールを Claude Code の (allowed, disallowed, 注記) に変換する。

    - "read"            → Read（frontmatter に search があれば Glob / Grep も）
    - "write(<パス>)"   → Edit(<パス>) と Write(<パス>)（そのファイルだけ）
    - deny "shell"      → Bash、deny "write" → Edit / Write / NotebookEdit
    - 常に Bash / WebFetch / WebSearch / Task / NotebookEdit を禁止
    frontmatter の tools は上限として扱う（無い種別のツールは許可しない）。
    frontmatter に tools が無い場合は、ハーネスのルールだけで決める。
    """
    notes: list[str] = []
    fm = None
    if frontmatter_tools is not None:
        fm = {t.lower() for t in frontmatter_tools}

    def permitted(kind: str) -> bool:
        return fm is None or kind in fm

    allowed: list[str] = []
    for rule in allow_tools:
        if rule == "read":
            if permitted("read"):
                allowed.append("Read")
            else:
                notes.append("frontmatter の tools に read が無いため Read を許可しない")
            if fm is not None and "search" in fm:
                allowed += ["Glob", "Grep"]
        elif rule.startswith("write(") and rule.endswith(")"):
            if not permitted("edit"):
                notes.append(f"frontmatter の tools に edit が無いため {rule} を許可しない")
                continue
            path = _write_rule_path(rule[len("write("):-1], cwd)
            allowed += [f"Edit({path})", f"Write({path})"]
        else:
            notes.append(f"変換できないルールを無視: {rule}")
    disallowed: list[str] = list(ALWAYS_DENY)
    for rule in deny_tools:
        for tool in DENY_MAP.get(rule, ()):
            if tool not in disallowed:
                disallowed.append(tool)
    # 重複を除く（順序は保つ）
    allowed = list(dict.fromkeys(allowed))
    # 許可したツールを同時に禁止しない（禁止が優先されるため）
    disallowed = [t for t in disallowed
                  if not any(a == t or a.startswith(t + "(") for a in allowed)]
    return allowed, disallowed, notes


# ---------------------------------------------------------------- 応答の解析
def parse_result(stdout: str) -> dict | None:
    """--output-format json の出力から result オブジェクトを取り出す。

    通常は1つの JSON オブジェクト。前後に別の出力が混ざっても拾えるよう、
    全体 → 末尾から行単位の順に試す。見つからなければ None。
    """
    text = (stdout or "").strip()
    if not text:
        return None
    candidates = [text] + [ln.strip() for ln in reversed(text.splitlines())]
    for c in candidates:
        if not c.startswith("{"):
            continue
        try:
            obj = json.loads(c)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and (obj.get("type") == "result"
                                      or "is_error" in obj or "result" in obj):
            return obj
    return None


def extract_tokens(obj: dict) -> dict:
    usage = obj.get("usage") or {}
    out = {}
    for src, dst in (("input_tokens", "inputTokens"),
                     ("output_tokens", "outputTokens"),
                     ("cache_read_input_tokens", "cacheReadTokens"),
                     ("cache_creation_input_tokens", "cacheWriteTokens")):
        v = usage.get(src)
        if isinstance(v, int):
            out[dst] = v
    return out


def extract_model(obj: dict) -> str:
    """modelUsage のうち最もコストの大きいモデル名（無ければ空）。"""
    mu = obj.get("modelUsage")
    if not isinstance(mu, dict) or not mu:
        return ""
    def cost(item):
        v = item[1].get("costUSD") if isinstance(item[1], dict) else None
        return v if isinstance(v, (int, float)) else 0.0
    return max(mu.items(), key=cost)[0]


def classify_error(blob: str) -> tuple[bool, str]:
    """(fatal か, 分類)。分類は "rate_limit" / "auth" / ""。"""
    low = (blob or "").lower()
    if any(k in low for k in RATE_LIMIT_KEYWORDS) or RATE_LIMIT_STATUS_RE.search(low):
        return True, "rate_limit"
    if any(k in low for k in AUTH_KEYWORDS) or AUTH_STATUS_RE.search(low):
        return True, "auth"
    return False, ""


# ---------------------------------------------------------------- 子プロセス環境
def child_env(base: dict | None = None) -> dict:
    env = dict(os.environ if base is None else base)
    # 取得用 GITHUB_TOKEN / GH_TOKEN は AI サービスに渡さない（copilot_runner と
    # 同じ扱い。Claude Code には不要で、渡す理由がない）。
    env.pop("GITHUB_TOKEN", None)
    env.pop("GH_TOKEN", None)
    # ANTHROPIC_API_KEY（と ANTHROPIC_AUTH_TOKEN）は除去する。Claude Code は
    # これらの環境変数があると保存済みのサブスクリプション認証（/login）より
    # 優先して API キー認証に切り替わり、Anthropic API の従量課金になる。
    # このハーネスは個人のサブスクリプション（ログイン済みの Claude Code）で
    # 動かす前提で、意図しない従量課金を防ぐため子プロセスに渡さない。
    # 親プロセスの環境は変えない。
    env.pop("ANTHROPIC_API_KEY", None)
    env.pop("ANTHROPIC_AUTH_TOKEN", None)
    return env


def _is_cmd_shim(bin_path: str) -> bool:
    return os.path.splitext(bin_path)[1].lower() in (".cmd", ".bat")


def role_prompt_mode(bin_path: str, role_prompt: str, configured: str = "auto") -> str:
    """役割定義の渡し方 "arg"（--append-system-prompt）/ "stdin" を決める。

    auto: 次のどちらかなら stdin（プロンプト先頭に埋め込む）、それ以外は arg。
      - 実行ファイルが .cmd / .bat（npm シム）：cmd.exe 経由になり、改行・
        引用符を含む長文の引数が壊れる（copilot.cmd で 2026-12-26 に実測した
        問題と同じ）
      - 本文が ARGV_ROLE_PROMPT_MAX 文字を超える
    """
    if configured in ("arg", "stdin"):
        return configured
    if _is_cmd_shim(bin_path) or len(role_prompt) > ARGV_ROLE_PROMPT_MAX:
        return "stdin"
    return "arg"


def embed_role_prompt(role_prompt: str, prompt: str) -> str:
    return ("===== 役割定義（システム指示として従うこと） =====\n"
            f"{role_prompt.strip()}\n"
            "===== 役割定義ここまで =====\n\n" + prompt)


def build_command(claude_bin: str, *, model: str | None,
                  allowed: list[str], disallowed: list[str],
                  role_prompt: str | None, role_mode: str,
                  extra_args=()) -> list[str]:
    cmd = [claude_bin, "-p", "--output-format", "json",
           "--permission-mode", "default"]
    if model:
        cmd += ["--model", model]
    if role_prompt and role_mode == "arg":
        cmd += ["--append-system-prompt", role_prompt]
    # 可変長オプションは "--allowedTools a b c" の形で渡す。プロンプトは
    # 位置引数に置かない（stdin）ので、後続の引数と混ざらない。
    # 許可が空のときは、どのツールも許可しない（事前確認など）
    if allowed:
        cmd += ["--allowedTools", *allowed]
    if disallowed:
        cmd += ["--disallowedTools", *disallowed]
    cmd += list(extra_args or ())
    return cmd


def run_claude(
    claude_bin: str,
    prompt: str,
    cwd: str,
    *,
    agent: str | None = None,
    agents_dir: str | None = None,
    model: str | None = None,
    allow_tools: tuple[str, ...] = (),
    deny_tools: tuple[str, ...] = (),
    timeout: int = 900,
    raw_log_path: str | None = None,
    role_prompt_setting: str = "auto",
    extra_args=(),
) -> CallResult:
    started = time.time()
    role_prompt = None
    fm_tools = None
    if agent:
        try:
            meta, role_prompt = load_agent(agents_dir or "", agent)
        except AgentDefinitionError as e:
            return CallResult(ok=False, error=str(e), fatal=True,
                              fatal_kind="agent", unit="usd")
        fm_tools = meta.get("tools")
    allowed, disallowed, _notes = convert_tools(allow_tools, deny_tools, cwd,
                                                fm_tools)
    role_mode = role_prompt_mode(claude_bin, role_prompt or "", role_prompt_setting)
    stdin_text = prompt
    if role_prompt and role_mode == "stdin":
        stdin_text = embed_role_prompt(role_prompt, prompt)
    # プロンプトは引数でなく標準入力で渡す（copilot_runner と同じ理由。
    # Windows の cmd シム経由でも長文・改行・引用符が壊れない）。
    # claude -p は位置引数のプロンプトが無ければ標準入力を読む。
    cmd = build_command(claude_bin, model=model, allowed=allowed,
                        disallowed=disallowed, role_prompt=role_prompt,
                        role_mode=role_mode, extra_args=extra_args)
    env = child_env()
    try:
        # encoding を明示（日本語 Windows の cp932 復号で UTF-8 の JSON が
        # 壊れないように。copilot_runner と同じ）
        proc = subprocess.run(
            cmd, cwd=cwd, input=stdin_text, capture_output=True, text=True,
            encoding="utf-8", errors="replace", env=env, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return CallResult(ok=False, seconds=time.time() - started,
                          error=f"timeout after {timeout}s", unit="usd")
    except OSError as e:
        return CallResult(ok=False, seconds=time.time() - started,
                          error=f"claude を起動できません（{claude_bin}）: {e}",
                          fatal=True, fatal_kind="not_found", unit="usd")
    seconds = time.time() - started

    if raw_log_path:
        with open(raw_log_path, "w", encoding="utf-8") as f:
            f.write(proc.stdout)
            if proc.stderr:
                f.write("\n--- STDERR ---\n")
                f.write(proc.stderr)

    obj = parse_result(proc.stdout)
    text = ""
    cost = 0.0
    tokens: dict = {}
    model_used = ""
    denials: list = []
    is_error = True
    if obj is not None:
        res = obj.get("result")
        text = res if isinstance(res, str) else ""
        c = obj.get("total_cost_usd")
        if isinstance(c, (int, float)):
            cost = float(c)
        tokens = extract_tokens(obj)
        model_used = extract_model(obj)
        d = obj.get("permission_denials")
        denials = d if isinstance(d, list) else []
        is_error = bool(obj.get("is_error")) or (
            obj.get("subtype") not in (None, "success"))
    ok = proc.returncode == 0 and obj is not None and not is_error
    error = ""
    fatal = False
    fatal_kind = ""
    if not ok:
        if obj is None:
            error = ((proc.stderr or "").strip()[-500:]
                     or f"応答の JSON を解析できません（exit code {proc.returncode}）")
        else:
            detail = text.strip() or (proc.stderr or "").strip()
            error = (f"{obj.get('subtype') or 'error'}: {detail}"[-500:]
                     if detail else f"{obj.get('subtype') or 'error'} "
                                    f"(exit code {proc.returncode})")
        # 判定は stderr と応答テキストだけで行う（JSON の数値項目に誤一致させない）
        blob = (proc.stderr or "") + "\n" + text
        if obj is None:
            blob += "\n" + (proc.stdout or "")[-2000:]
        fatal, fatal_kind = classify_error(blob)
    return CallResult(
        ok=ok,
        text=text,
        credits=0.0,
        tokens=tokens,
        seconds=round(seconds, 1),
        exit_code=proc.returncode,
        files_modified=[],
        error=error,
        fatal=fatal,
        raw_events=1 if obj is not None else 0,
        cost=cost,
        unit="usd",
        model=model_used,
        fatal_kind=fatal_kind,
        permission_denials=denials,
    )
