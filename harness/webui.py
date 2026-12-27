"""要約状況確認 Web UI（ステップ3：一覧＋成果物閲覧＋実行制御）。

設計は docs/webui-design.md に従う。Python 標準ライブラリのみで、
127.0.0.1 にバインドするローカル専用サーバ。状態の正本は従来どおり
state.json と成果物フォルダに置き、Web UI 専用の DB は持たない。

ステップ1：GET /（一覧画面）と GET /api/issues。
ステップ2：GET /api/issues/<番号>/artifact?name=<ファイル名>（設計 §5）と
一覧画面の成果物表示ペイン（生テキスト表示。設計 §10）。
次バージョン調整：一覧の番号・タイトルから元の GitHub issue へリンク
（config の fetch.owner／repo から組み立て。無ければリンク無し）。成果物は
同一画面のペインではなく別タブの GET /artifact?num=<番号>&name=<ファイル名>
で表示する（本文・コピーボタン・全選択ボタン。判定は artifact API と共通）。
ステップ3：POST /api/run と GET /api/run/status（設計 §5・§6）。
POST には起動ごとのランダムトークンを X-WebUI-Token ヘッダで要求する
（設計 §7）。ハーネスは [sys.executable, harness.py, --items ...] の
引数リストで子プロセス起動し、シェルを介さない。

次バージョン調整（#32）：別タブページで .md をテキスト／プレビュー切替表示。
プレビューは同梱の marked（GET /vendor/marked.min.js）で HTML 化し、
DOMPurify（GET /vendor/dompurify.min.js）でサニタイズしてから表示する。
```plantuml ブロックは POST /api/plantuml（config の plantuml_jar を設定した
場合のみ有効。ローカルの PlantUML jar を SANDBOX プロファイルで起動）で
SVG 化し、img の data URI として表示する。未設定時はコードブロックのまま。

#43：POST /api/fetch で取得のみ（harness.py --fetch-only --check-updates）を
子プロセスで起動する。実行制御（CSRF トークン・同時実行1つ・進捗ポーリング・
ログ）は要約実行と共通で、取得と要約は同時に走らない。更新チェックの結果は
子プロセス（ハーネス）が保存先の stale.json に書き、一覧 API はそれを読む
だけ（ページ表示のたびに GitHub API は呼ばない）。「更新あり」の完了済み件は
要約実行で選べ、選んだ件は --force-items（再取得して翻訳から再実行）になる。

#57：失敗件は確認ダイアログで「途中から再開」（既定。--reset-failed）と
「最初から再実行」（--force-items。--reset-failed は付けない）を選べる。
POST /api/run の rerun_failed（最初から再実行する失敗件の番号の配列）で受け、
失敗件以外・items 外の番号は 400。

#49：複数対象。config.json の targets（無ければ fetch の1件）から対象を選ぶ。
対象の解決は targets.py に一本化し、各 API は対象ごとの実効 config で動く。
対象の指定はクエリ文字列 target=<name>（GET /api/issues、artifact API、
GET /artifact、POST /api/run、POST /api/fetch で共通）。未指定は先頭の
対象（後方互換）、不正（存在しない・空・複数指定）は 400。対象一覧は
GET /api/targets。子プロセスには --target <name> を渡す。

#51：AI サービス（copilot / claude）。画面上部のリストボックスで選び、
POST /api/run の本文 backend（省略時は config の backend、不正値は 400）を
子プロセスに --backend で渡す。GET /api/issues の backend=<名前>（不正は
400）で、累計・予算・概算・件の消費をそのサービスの単位（credits / USD）で
返す（totals には両サービスの累計）。取得（POST /api/fetch）は AI サービスに
依存しないので backend を渡さない。

検証用の差し替え口：環境変数 WEBUI_HARNESS_SCRIPT に Python スクリプトの
パスを指定して起動すると、harness.py の代わりにそのスクリプトを同じ引数で
起動する（モック検証用。未設定時は通常どおり harness.py）。取得も同じ
差し替え口を使う。
"""
from __future__ import annotations

import argparse
import hmac
import html
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import backends as B  # noqa: E402
import fetcher  # noqa: E402
import github_client  # noqa: E402
import harness as H  # noqa: E402
import stale as S  # noqa: E402
import targets as T  # noqa: E402

DEFAULT_PORT = 8765
ARTIFACT_NAMES = ("final.md", "translated.md", "plan.md",
                  "draft.md", "review.json")
STAGE_LABELS = {
    "translated": "翻訳済み",
    "planned": "計画済み",
    "drafted": "下書き済み",
    "reviewed": "レビュー済み",
    "fixed": "修正済み",
    "verified": "検証済み",
}
STATUS_LABELS = {"done": "完了", "failed": "失敗", "pending": "未要約",
                 "running": "実行中"}
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}
# 番号は ASCII 数字のみ（str.isdigit は全角・他言語の数字も通すため使わない）
ARTIFACT_PATH_RE = re.compile(r"/api/issues/([0-9]{1,9})/artifact", re.ASCII)
ARTIFACT_MAX_BYTES = 5 * 1024 * 1024
# 別タブ表示ページ GET /artifact?num=<番号>&name=<ファイル名> の番号
ARTIFACT_NUM_RE = re.compile(r"[0-9]{1,9}", re.ASCII)
# GitHub の owner／repo として使える文字（これ以外を含む設定ではリンクを張らない）
GITHUB_NAME_RE = re.compile(r"[A-Za-z0-9_.-]{1,100}", re.ASCII)

# ---- 実行制御（設計 §5・§6）
HARNESS_SCRIPT = os.path.join(HERE, "harness.py")
HARNESS_OVERRIDE_ENV = "WEBUI_HARNESS_SCRIPT"
RUN_LOG_NAME = "webui-run.log"
RUN_MAX_ITEMS = 50
RUN_BODY_MAX_BYTES = 64 * 1024
ISSUE_NUMBER_MAX = 999_999_999
DEFAULT_ESTIMATE_PER_ITEM = 40.0   # 完了実績が無いときの1件あたり概算（credits）
PREFLIGHT_ESTIMATE = 7.0           # 事前確認（preflight）分の概算（credits）
# AI サービスごとの概算の既定値（#51。単位はそのサービスのもの）。
# claude（USD）は 1件＝5役割×数ターンを Sonnet 料金で見積もった目安
ESTIMATE_DEFAULTS = {
    "copilot": {"per_item": DEFAULT_ESTIMATE_PER_ITEM,
                "preflight": PREFLIGHT_ESTIMATE},
    "claude": {"per_item": 1.0, "preflight": 0.05},
}
LOG_TAIL_LINES = 40
LOG_TAIL_BYTES = 16 * 1024
# ハーネスの進捗行「[i/n] issue #番号 (...)」
PROGRESS_RE = re.compile(r"\[([0-9]+)/([0-9]+)\] issue #([0-9]+)", re.ASCII)
ROLE_ORDER = ("translator", "planner", "writer", "reviewer", "fixer")
ROLE_LABELS = {"translator": "翻訳", "planner": "計画", "writer": "執筆",
               "reviewer": "レビュー", "fixer": "修正"}
EXIT_MESSAGES = {
    0: "正常終了しました",
    2: "エラーで停止しました（取得エラー・事前確認失敗・致命的エラー等。ログ末尾を確認してください）",
    3: "予算ガード（stop）により停止しました。残りの件は未要約のままです",
    130: "中断されました（状態は保存済み）",
}
FETCH_EXIT_MESSAGES = {
    0: "取得が完了しました",
    2: "取得でエラーが発生しました（理由は下記・ログ末尾を確認してください）",
    130: "取得が中断されました",
}
# 画面・API に出さない環境変数（ログ末尾表示時に値を伏せる）
SECRET_ENV_NAMES = ("GITHUB_TOKEN", "GH_TOKEN", "COPILOT_GITHUB_TOKEN")
# POST に要求するトークン（Web UI の起動ごとに生成。設計 §7）
RUN_TOKEN = secrets.token_urlsafe(32)

# ---- 同梱ライブラリの配信（許可リスト。URL パス → harness/vendor 内の固定名）
VENDOR_DIR = os.path.join(HERE, "vendor")
VENDOR_FILES = {
    "/vendor/marked.min.js": "marked.min.js",
    "/vendor/dompurify.min.js": "dompurify.min.js",
}
# 内容は版ごとに固定なのでキャッシュさせる（版を上げたらファイル名ごと替える想定）
VENDOR_CACHE_CONTROL = "public, max-age=86400"

# ---- PlantUML（ローカル jar 方式。config の plantuml_jar 設定時のみ有効）
PLANTUML_BODY_MAX_BYTES = 64 * 1024     # 図テキスト（JSON 本文）の上限
PLANTUML_SVG_MAX_BYTES = 5 * 1024 * 1024
PLANTUML_TIMEOUT_SEC = 30
PLANTUML_CONCURRENCY = 2                # 同時に起動する JVM の上限
PLANTUML_SLOTS = threading.BoundedSemaphore(PLANTUML_CONCURRENCY)
# 外部ファイル・ネットワーク・環境変数に触れる前処理命令は、PlantUML 側の
# SANDBOX プロファイルに加えて、起動前にも拒否する（多重防御）。
# 標準ライブラリの !include <C4/C4_Container> 形式（jar 内蔵）だけは許す。
PLANTUML_FORBIDDEN = [
    (re.compile(r"^[ \t]*!(?:include\w*|import)\b(?![ \t]*<)", re.I | re.M),
     "!include / !import（標準ライブラリの <...> 形式以外）"),
    (re.compile(r"^[ \t]*!theme\b[^\n]*\bfrom\b", re.I | re.M),
     "!theme ... from"),
    (re.compile(r"%(?:load_json|getenv|get_all_\w+|file_exists|filename|dirpath"
                r"|call_user_func|invoke_procedure)\b", re.I),
     "%load_json / %getenv 等の外部参照関数"),
]
# PlantUML に引き継ぐ環境変数（トークン等は渡さない）
PLANTUML_ENV_KEEP = ("PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR",
                     "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "JAVA_HOME",
                     "LANG", "LC_ALL", "LC_CTYPE")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class TargetRequestError(Exception):
    """リクエストの対象指定の不備（400）または config の対象設定の不備（500）。"""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def resolve_request_target(params: dict) -> tuple[dict, dict, list[dict]]:
    """クエリ（parse_qs(keep_blank_values=True) の結果）の target から対象を解決する。

    戻り値: (対象, 実効 config, 全対象の一覧)。target 未指定は先頭の対象。
    指定が空・複数・設定に無い場合は 400、config の targets 自体の不備は 500。
    """
    values = params.get("target")
    name = None
    if values is not None:
        if len(values) != 1 or not values[0].strip():
            raise TargetRequestError(400, "target は対象の name を1つ指定してください")
        name = values[0]
    cfg = H.load_config()
    try:
        all_targets = T.list_targets(cfg)
    except T.TargetError as e:
        raise TargetRequestError(500, f"config.json の対象設定が不正です: {e}")
    if name is None:
        target = all_targets[0]
    else:
        found = [t for t in all_targets if t["name"] == name]
        if not found:
            raise TargetRequestError(400, f"対象「{name}」は設定にありません")
        target = found[0]
    return target, T.effective_config(cfg, target), all_targets


class ArtifactError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def read_artifact(cfg: dict, number: int, name: str) -> str:
    """成果物を読む（設計 §5・§7：許可リスト方式）。

    パスは RUNS_DIR／番号（int を文字列化したもの）／許可リストの固定名
    からのみ組み立て、利用者の入力文字列をパスに直接使わない。
    """
    if name not in ARTIFACT_NAMES:
        raise ArtifactError(400, "name は "
                            + " / ".join(ARTIFACT_NAMES) + " のいずれかです")
    fixed_name = ARTIFACT_NAMES[ARTIFACT_NAMES.index(name)]
    runs_dir = os.path.realpath(H.default_runs_dir(cfg))
    path = os.path.join(runs_dir, str(number), fixed_name)
    # 念のため、シンボリックリンク等で RUNS_DIR の外へ出ていないことも確かめる
    real = os.path.realpath(path)
    if os.path.dirname(os.path.dirname(real)) != runs_dir:
        raise ArtifactError(404, "成果物がありません")
    if not os.path.isfile(real):
        raise ArtifactError(404, "成果物がありません")
    try:
        if os.path.getsize(real) > ARTIFACT_MAX_BYTES:
            raise ArtifactError(413, "成果物が大きすぎるため表示できません")
        # newline="" で改行を変換せず、ファイルの内容をそのまま返す
        with open(real, encoding="utf-8", errors="replace", newline="") as f:
            return f.read()
    except OSError as e:
        raise ArtifactError(500, f"成果物を読めませんでした: {e}")


def read_vendor(url_path: str) -> bytes | None:
    """同梱ライブラリを読む。許可リストにある URL パスのみ（無ければ None）。

    パスは VENDOR_DIR と許可リストの固定名からのみ組み立て、要求パスの
    文字列をファイルパスに使わない。
    """
    fixed = VENDOR_FILES.get(url_path)
    if fixed is None:
        return None
    path = os.path.join(VENDOR_DIR, fixed)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


class PlantUMLError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def plantuml_settings(cfg: dict) -> tuple[str, str] | None:
    """(java コマンド, jar の絶対パス)。未設定・jar 不在なら None。

    plantuml_jar の相対パスは harness フォルダ基準。java は plantuml_java
    （既定 "java"。PATH から探す）。
    """
    jar = cfg.get("plantuml_jar")
    if not isinstance(jar, str) or not jar.strip():
        return None
    jar = os.path.expanduser(jar.strip())
    if not os.path.isabs(jar):
        jar = os.path.join(HERE, jar)
    jar = os.path.abspath(jar)
    if not os.path.isfile(jar):
        return None
    java = cfg.get("plantuml_java")
    if not isinstance(java, str) or not java.strip():
        java = "java"
    return java.strip(), jar


def parse_plantuml_request(body: bytes) -> str:
    """POST /api/plantuml の本文 {"source": "..."} を検証し、図テキストを返す。"""
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise PlantUMLError(400, "本文は JSON で送ってください")
    if not isinstance(data, dict) or not isinstance(data.get("source"), str):
        raise PlantUMLError(400, "本文は {\"source\": \"図テキスト\"} の形で送ってください")
    source = data["source"].replace("\r\n", "\n").replace("\r", "\n")
    if not source.strip():
        raise PlantUMLError(400, "図テキストが空です")
    if "\x00" in source:
        raise PlantUMLError(400, "図テキストに使えない文字が含まれています")
    for pattern, label in PLANTUML_FORBIDDEN:
        if pattern.search(source):
            raise PlantUMLError(422, f"外部参照を含む図は変換できません（{label}）")
    starts = re.findall(r"^[ \t]*@start\w*", source, re.M)
    if len(starts) > 1:
        raise PlantUMLError(422, "1つのブロックに図は1つまでです")
    if not starts:
        source = "@startuml\n" + source.rstrip("\n") + "\n@enduml"
    return source + "\n"


def render_plantuml(cfg: dict, source: str) -> bytes:
    """ローカルの PlantUML jar で図テキストを SVG にする。

    java -jar <jar> -tsvg -pipe 相当を引数リストで起動し（シェルを介さない）、
    図テキストは標準入力で渡す。SANDBOX プロファイル（ローカルファイル・
    ネットワークへのアクセス不可）を指定し、作業フォルダは空の一時フォルダ、
    環境変数はトークン等を除いた最小限にする。
    """
    settings = plantuml_settings(cfg)
    if settings is None:
        raise PlantUMLError(501, "PlantUML は未設定です（config.json の plantuml_jar）")
    java, jar = settings
    cmd = [java, "-Djava.awt.headless=true",
           "-DPLANTUML_SECURITY_PROFILE=SANDBOX",
           "-jar", jar, "-tsvg", "-pipe", "-charset", "UTF-8"]
    env = {k: os.environ[k] for k in PLANTUML_ENV_KEEP if k in os.environ}
    env["PLANTUML_SECURITY_PROFILE"] = "SANDBOX"
    if not PLANTUML_SLOTS.acquire(timeout=PLANTUML_TIMEOUT_SEC):
        raise PlantUMLError(503, "PlantUML の変換が混み合っています。しばらくして再表示してください")
    try:
        with tempfile.TemporaryDirectory(prefix="webui-plantuml-") as work:
            try:
                proc = subprocess.run(
                    cmd, input=source.encode("utf-8"), capture_output=True,
                    cwd=work, env=env, timeout=PLANTUML_TIMEOUT_SEC, shell=False)
            except subprocess.TimeoutExpired:
                raise PlantUMLError(504, f"PlantUML が {PLANTUML_TIMEOUT_SEC} 秒以内に終わりませんでした")
            except OSError as e:
                raise PlantUMLError(501, f"java を起動できませんでした（{e}）")
    finally:
        PLANTUML_SLOTS.release()
    out = proc.stdout
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", errors="replace").strip()[-500:]
        raise PlantUMLError(422, "PlantUML が図を変換できませんでした（終了コード "
                            f"{proc.returncode}）" + (f": {_redact(detail)}" if detail else ""))
    if len(out) > PLANTUML_SVG_MAX_BYTES:
        raise PlantUMLError(502, "PlantUML の出力が大きすぎます")
    if b"<svg" not in out[:4096]:
        raise PlantUMLError(502, "PlantUML の出力が SVG ではありません")
    return out


def issue_url_base(cfg: dict) -> str | None:
    """元 issue へのリンクの基底 URL（https://github.com/<owner>/<repo>/issues/）。

    config の fetch.owner／fetch.repo が無い、または GitHub の名前として
    不正な文字を含む場合は None（リンク無しの通常表示にする）。
    """
    fetch = cfg.get("fetch") or {}
    if not isinstance(fetch, dict):
        return None
    owner, repo = fetch.get("owner"), fetch.get("repo")
    if not (isinstance(owner, str) and isinstance(repo, str)):
        return None
    if not (GITHUB_NAME_RE.fullmatch(owner) and GITHUB_NAME_RE.fullmatch(repo)):
        return None
    if owner in (".", "..") or repo in (".", ".."):
        return None
    return f"https://github.com/{owner}/{repo}/issues/"


def _read_title(candidates: list[str]) -> str | None:
    """候補ファイルの先頭見出し（# ...）をタイトルとして読む。"""
    for path in candidates:
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("# "):
                        return line[2:].strip() or None
                    if line:
                        break
        except OSError:
            continue
    return None


TITLE_JA_MAX_BYTES = 64 * 1024   # 先頭 H1 を探すのに読む translated.md の上限


def _read_title_ja(workdir: str) -> str | None:
    """成果物フォルダの translated.md の先頭 H1（AI明示行は飛ばす）。無ければ None。"""
    path = os.path.join(workdir, "translated.md")
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            head = f.read(TITLE_JA_MAX_BYTES)
    except OSError:
        return None
    return H.V.leading_h1(head)


def _failure_reason(rec: dict) -> str | None:
    failure = rec.get("failure")
    if isinstance(failure, str) and failure:
        return failure
    if isinstance(failure, dict):
        reason = failure.get("reason") or failure.get("error")
        if isinstance(reason, str) and reason:
            return reason
    translation = rec.get("translation")
    if isinstance(translation, dict) and translation.get("status") == "failed":
        reason = translation.get("reason")
        if isinstance(reason, str) and reason:
            return reason
    return None


def collect_payload(cfg: dict, backend: str | None = None) -> dict:
    """設計 §4 の判定方法で issue 一覧ペイロードを組み立てる。

    backend は表示中の AI サービス（#51）。累計・予算・概算はそのサービスの
    単位で返す（totals には両サービスの累計を単位つきで入れる）。None なら
    config の backend（無ければ copilot）。
    """
    if backend is None:
        backend = B.resolve_backend(cfg)
    warnings: list[str] = []
    runs_dir = H.default_runs_dir(cfg)
    state_path = os.path.join(runs_dir, "state.json")
    log_path = os.path.join(runs_dir, "run-log.jsonl")
    input_base = fetcher.effective_input_base(cfg)

    try:
        discovered = set(H.discover_items(cfg))
    except Exception as e:  # 入力フォルダの異常で画面を落とさない
        discovered = set()
        warnings.append(f"取得済み入力の走査に失敗しました: {e}")

    # state.json が使えない場合の表示方針（#47）。final.md がある件は成果物から
    # 完了と判定するため、「全件未要約」ではない
    no_state_note = ("final.md がある件は成果物から「完了」と判定し（verdict・"
                     "消費 credits は不明のため空欄）、それ以外は「未要約」として"
                     "表示しています。")
    state_items: dict = {}
    if not os.path.isfile(state_path):
        warnings.append("state.json がありません（git 管理外のため、clone した環境"
                        "では作られていません）。" + no_state_note)
    else:
        try:
            with open(state_path, encoding="utf-8") as f:
                state = json.load(f)
            if isinstance(state, dict) and isinstance(state.get("items"), dict):
                state_items = state["items"]
            else:
                warnings.append("state.json の形式が想定と違います。" + no_state_note)
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as e:
            warnings.append(f"state.json を読めませんでした（{e}）。" + no_state_note)

    artifact_nums: set[int] = set()
    if os.path.isdir(runs_dir):
        for name in os.listdir(runs_dir):
            if name.isdigit() and os.path.isdir(os.path.join(runs_dir, name)):
                artifact_nums.add(int(name))

    state_nums = {int(k) for k in state_items if str(k).isdigit()}
    numbers = sorted(discovered | state_nums | artifact_nums)

    # 累計はサービスごとに分けて数える（#51。backend の無い既存行は copilot）
    totals_raw = {b: 0.0 for b in B.BACKENDS}
    if os.path.isfile(log_path):
        try:
            with open(log_path, encoding="utf-8", errors="replace"):
                pass
            totals_raw = B.sum_log_all(log_path)
        except OSError as e:
            warnings.append(f"run-log.jsonl を読めませんでした: {e}")
    totals = {}
    settings = B.check_config(cfg)  # サービス設定は backends.py 経由で読む（#53）
    for b in B.BACKENDS:
        warn, stop = B.budget_for(cfg, b)
        totals[b] = {"label": B.LABELS[b], "unit": B.unit_of(b),
                     "unit_label": B.unit_label(b),
                     "total": round(totals_raw[b], 6), "warn": warn, "stop": stop}

    # 更新チェックの結果（#43）。無い・壊れている場合は全件「更新なし」
    stale_data, stale_warning = S.load_stale(runs_dir)
    if stale_warning:
        warnings.append(stale_warning)
    stale_map = stale_data["stale"] if stale_data else {}

    url_base = issue_url_base(cfg)
    issues = []
    for num in numbers:
        rec = state_items.get(str(num)) or {}
        raw_status = rec.get("status") if isinstance(rec, dict) else None
        workdir = os.path.join(runs_dir, str(num))
        final_exists = H.has_final(runs_dir, num)
        # 判定の優先順位は harness.judge_status を参照（ハーネスの対象選定と共通）
        status, done_source = H.judge_status(rec, final_exists)
        stage = STAGE_LABELS.get(raw_status) if status == "pending" else None
        if status == "done" and done_source == "artifact":
            # 成果物から判定した完了は、verdict・credits を推測しない
            rec = {}
            status_note = ("state.json に完了の記録が無いため、成果物（final.md）の"
                           "存在から完了と判定しています")
        elif final_exists and status != "done":
            status_note = "final.md あり（検証を通っていない版）"
        else:
            status_note = None
        title = _read_title([
            os.path.join(workdir, "input_issue.md"),
            os.path.join(input_base, "issues", f"issue_{num}.md"),
        ])
        credits = rec.get("credits_total") if isinstance(rec, dict) else None
        # サービスごとの件の消費（#51）。記録が無い・0 のサービスは None
        costs = {}
        for b in B.BACKENDS:
            v = rec.get(B.total_key(b)) if isinstance(rec, dict) else None
            costs[b] = v if isinstance(v, (int, float)) and (
                v or b == "copilot") else None
        is_stale, remote_updated_at = _stale_for(stale_map, num, status, workdir)
        issues.append({
            "number": num,
            "title": title,
            "title_ja": _read_title_ja(workdir),
            "url": f"{url_base}{num}" if url_base else None,
            "status": status,
            "status_label": STATUS_LABELS[status],
            "raw_status": raw_status,
            "done_source": done_source,
            "status_note": status_note,
            "stage": stage,
            "fetched": num in discovered,
            "verdict": rec.get("verdict") if isinstance(rec, dict) else None,
            "credits": credits if isinstance(credits, (int, float)) else None,
            "costs": costs,
            "backend": rec.get("backend") if isinstance(rec, dict) else None,
            "failure_reason": _failure_reason(rec) if status == "failed" else None,
            "stale": is_stale,
            "remote_updated_at": remote_updated_at,
            "artifacts": {
                name: os.path.isfile(os.path.join(workdir, name))
                for name in ARTIFACT_NAMES
            },
        })

    fetch = cfg.get("fetch") or {}
    return {
        "target": {
            "name": (cfg.get("target") or {}).get("name"),
            "owner": fetch.get("owner"),
            "repo": fetch.get("repo"),
            "milestone": fetch.get("milestone"),
            "state": fetch.get("state"),
        },
        # 互換用（Copilot の credits）。画面は backend / totals を使う
        "total_credits": round(totals_raw["copilot"], 4),
        # API の項目名は互換のため据え置き（値は backends.copilot の解決値）
        "budget_warn_credits": settings["copilot"]["budget_warn"],
        "budget_stop_credits": settings["copilot"]["budget_stop"],
        "backend": backend,
        "default_backend": B.resolve_backend(cfg),
        "backends": [{"name": b, "label": B.LABELS[b],
                      "unit_label": B.unit_label(b)} for b in B.BACKENDS],
        "totals": totals,
        "estimate": estimate_basis(issues, backend),
        "update_check": ({
            "checked_at": stale_data.get("checked_at"),
            "stale_count": sum(1 for i in issues if i["stale"]),
        } if stale_data else None),
        "fetch_available": fetch_unavailable_reason(cfg) is None,
        "warnings": warnings,
        "issues": issues,
    }


def _stale_for(stale_map: dict, num: int, status: str,
               workdir: str) -> tuple[bool, str | None]:
    """一覧の1件について (更新ありか, GitHub 側 updated_at) を返す。

    更新ありは完了済み（done）件だけ。stale.json の記録に加えて、手元の
    基準（input_meta.json／input_issue.md の mtime）と表示時にも突き合わせ、
    再実行等で手元が新しくなった件は更新なしとする（stale.json の消し漏れ
    があっても表示が残らないようにするため。GitHub API は呼ばない）。
    """
    entry = stale_map.get(str(num))
    if status != "done" or not isinstance(entry, dict):
        return False, None
    remote = entry.get("remote_updated_at")
    if S.parse_time(remote) is None:
        return False, None
    basis = S.local_basis(workdir)
    if basis is not None and not S.is_newer(remote, basis[0]):
        return False, None
    return True, remote


def github_auth_available() -> bool:
    """取得に使う GitHub 認証が使えそうか（値は見ない・出さない）。

    github_client と同じ順で、環境変数 GITHUB_TOKEN、無ければ Muse 環境専用の
    フォールバック（dynamic_credentials のフォルダがあるか）を見る。
    """
    if os.environ.get("GITHUB_TOKEN"):
        return True
    return os.path.isdir(github_client._DC_DIR)


def fetch_unavailable_reason(cfg: dict) -> str | None:
    """Web UI から取得（再取得）できない理由。できるなら None。"""
    if cfg.get("input_base"):
        return ("config.json の input_base が指定されている（外部で取得済みの"
                "入力を使う設定）ため、取得はできません")
    fetch = cfg.get("fetch")
    if not isinstance(fetch, dict) or not all(
            isinstance(fetch.get(k), str) and fetch.get(k)
            for k in ("owner", "repo", "milestone", "state")):
        return "config.json の fetch に owner / repo / milestone / state を設定してください"
    return None


def estimate_basis(issues: list[dict], backend: str = "copilot") -> dict:
    """概算の根拠（設計 §6。#51 で AI サービスごと）。

    そのサービスで完了した issue の件の消費の平均（実績が無ければ既定値。
    copilot 40 credits、claude 1.0 USD）× 件数 ＋ 事前確認分。あくまで目安。
    単位は backend のもの（unit / unit_label に入れる）。
    """
    done = []
    for i in issues:
        if i["status"] != "done":
            continue
        v = (i.get("costs") or {}).get(backend)
        if v is None and backend == "copilot":
            v = i.get("credits")
        # 別サービスで完了した件（このサービスの消費が 0）は実績に数えない
        if isinstance(v, (int, float)) and v > 0:
            done.append(v)
    defaults = ESTIMATE_DEFAULTS[backend]
    if done:
        per_item = sum(done) / len(done)
        basis = f"完了 {len(done)} 件の実績平均"
    else:
        per_item = defaults["per_item"]
        basis = "実績なしのため既定値"
    digits = 4 if B.unit_of(backend) == "usd" else 2
    return {"per_item": round(per_item, digits), "preflight": defaults["preflight"],
            "basis": basis, "backend": backend, "unit": B.unit_of(backend),
            "unit_label": B.unit_label(backend)}


def estimate_credits(basis: dict, count: int) -> float:
    """概算（単位は basis の unit。名前は互換のため credits のまま）。"""
    if count <= 0:
        return 0.0
    digits = 2 if basis.get("unit") == "usd" else 1
    return round(basis["per_item"] * count + basis["preflight"], digits)


class RunError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def parse_run_request(body: bytes) -> tuple[list[int], bool | None, bool]:
    """POST /api/run の本文を検証する（形式のみ。母集合との照合は別）。

    戻り値: (番号, reset_failed, rerun_stale)。rerun_stale は「更新ありの
    完了済み件を、成果物を上書きして再実行する」ことへの明示の同意（#43）。
    失敗件の最初から再実行（rerun_failed）は parse_rerun_failed で検証する。
    """
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RunError(400, "本文は JSON で送ってください")
    if not isinstance(data, dict):
        raise RunError(400, "本文は {\"items\": [...]} の形で送ってください")
    items = data.get("items")
    if not isinstance(items, list) or not items:
        raise RunError(400, "items に issue 番号の配列（1件以上）を指定してください")
    if len(items) > RUN_MAX_ITEMS:
        raise RunError(400, f"一度に実行できるのは {RUN_MAX_ITEMS} 件までです")
    numbers: list[int] = []
    for x in items:
        # bool は int の派生型なので明示的に除外する。文字列・小数も不可
        if type(x) is not int or not (1 <= x <= ISSUE_NUMBER_MAX):
            raise RunError(400, f"issue 番号が不正です: {json.dumps(x, ensure_ascii=False)}")
        if x in numbers:
            raise RunError(400, f"issue 番号が重複しています: {x}")
        numbers.append(x)
    reset_failed = data.get("reset_failed")
    if reset_failed is not None and not isinstance(reset_failed, bool):
        raise RunError(400, "reset_failed は true / false で指定してください")
    rerun_stale = data.get("rerun_stale", False)
    if not isinstance(rerun_stale, bool):
        raise RunError(400, "rerun_stale は true / false で指定してください")
    return numbers, reset_failed, rerun_stale


def parse_rerun_failed(body: bytes, numbers: list[int]) -> list[int]:
    """POST /api/run の本文の rerun_failed（#57）。形式と選択との照合のみ。

    rerun_failed は「途中再開ではなく、再取得して最初から再実行する失敗件」の
    issue 番号の配列（省略時・空配列は従来どおり全件途中再開）。items に含まれ
    ない番号・重複・番号以外は 400。失敗件かどうかの照合は呼び出し側で行う。
    本文の形式自体は parse_run_request で検証済みであること。
    """
    data = json.loads(body.decode("utf-8"))
    value = data.get("rerun_failed", [])
    if value is None:
        value = []
    if not isinstance(value, list):
        raise RunError(400, "rerun_failed は最初から再実行する失敗件の issue 番号の"
                            "配列で指定してください")
    picked: list[int] = []
    for x in value:
        if type(x) is not int:
            raise RunError(400, "rerun_failed の issue 番号が不正です: "
                           + json.dumps(x, ensure_ascii=False))
        if x not in numbers:
            raise RunError(400, f"rerun_failed の #{x} は items（選択した件）に"
                                "含まれていません")
        if x in picked:
            raise RunError(400, f"rerun_failed の issue 番号が重複しています: {x}")
        picked.append(x)
    return picked


def parse_run_backend(body: bytes, cfg: dict) -> str:
    """POST /api/run の本文の backend（#51）。省略時は config の backend。

    不正値（copilot / claude 以外・文字列以外）は 400。本文の形式自体は
    parse_run_request で検証済みであること。
    """
    data = json.loads(body.decode("utf-8"))
    value = data.get("backend")
    try:
        if value is None:
            return B.resolve_backend(cfg)
        return B.validate_backend(value)
    except B.BackendError as e:
        raise RunError(400, str(e))


def _redact(text: str) -> str:
    for name in SECRET_ENV_NAMES:
        value = os.environ.get(name)
        if value and len(value) >= 4:
            text = text.replace(value, "***")
    return text


def _read_from(path: str, offset: int, max_bytes: int) -> str:
    """path の offset 以降の末尾 max_bytes 分を文字列で返す。"""
    try:
        size = os.path.getsize(path)
        start = max(offset, size - max_bytes)
        if start >= size:
            return ""
        with open(path, "rb") as f:
            f.seek(start)
            data = f.read(size - start)
    except OSError:
        return ""
    text = data.decode("utf-8", errors="replace")
    if start > offset:  # 途中から読んだ場合、先頭の欠けた行は捨てる
        text = text.split("\n", 1)[-1]
    return text


def _sum_credits_from(path: str, offset: int, backend: str = "copilot") -> float:
    """run-log の offset 以降の、backend の行の合計（単位は backend のもの）。"""
    return B.sum_log(path, backend, offset=offset)


def _file_size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


class RunManager:
    """Web UI が起動したハーネス実行（同時に1つ）を管理する（設計 §6）。

    実行中フラグと子プロセス参照をプロセス内に持つ。Web UI を再起動すると
    この情報は失われるが、結果は state.json に残る。
    """

    def __init__(self, script: str, overridden: bool):
        self.script = script
        self.overridden = overridden
        self.lock = threading.Lock()
        self.info: dict | None = None

    def _active(self) -> bool:
        return self.info is not None and self.info["exit_code"] is None

    def start(self, cfg: dict, body: bytes) -> dict:
        with self.lock:
            if self._active():
                raise RunError(409, self._busy_message())
            numbers, _requested_reset, rerun_stale = parse_run_request(body)
            rerun_failed = parse_rerun_failed(body, numbers)
            backend = parse_run_backend(body, cfg)
            payload = collect_payload(cfg, backend)
            by_num = {i["number"]: i for i in payload["issues"]}
            unknown = [n for n in numbers if n not in by_num]
            if unknown:
                raise RunError(400, "一覧にない issue 番号です: "
                               + ", ".join(str(n) for n in unknown))
            done = [n for n in numbers if by_num[n]["status"] == "done"]
            not_stale = [n for n in done if not by_num[n].get("stale")]
            if not_stale:
                raise RunError(400, "完了済み（更新なし）の issue は実行できません: "
                               + ", ".join(str(n) for n in not_stale))
            # 失敗件の最初から再実行（#57）は、失敗件にだけ適用できる（安全側で拒否）
            not_failed = [n for n in rerun_failed
                          if by_num[n]["status"] != "failed"]
            if not_failed:
                raise RunError(400, "rerun_failed（最初から再実行）は失敗件にだけ指定"
                               "できます。失敗件ではない issue: "
                               + ", ".join(str(n) for n in not_failed))
            # 更新ありの完了済み件は、再取得して最初から再実行する（#43）。
            # 成果物を上書きするため、本文での明示の同意を必須にする
            if done and not rerun_stale:
                raise RunError(400, "更新ありの完了済み件 "
                               + ", ".join(str(n) for n in done)
                               + " を含みます。成果物を上書きして再実行する場合は"
                               " rerun_stale: true を指定してください")
            # --force-items は選択順（--items の順）にそろえる
            force = [n for n in numbers if n in done or n in rerun_failed]
            if force:
                reason = fetch_unavailable_reason(cfg)
                if reason is None and not (cfg.get("fetch") or {}).get("enabled"):
                    reason = "config.json の fetch.enabled が true ではありません"
                if reason is None and not github_auth_available():
                    reason = ("GITHUB_TOKEN が未設定です。再実行には issue の再取得が"
                              "必要なため、Web UI を起動するターミナルで設定してください")
                if reason:
                    kinds = [k for k, xs in (("更新あり件", done),
                                             ("失敗件", rerun_failed)) if xs]
                    raise RunError(400, "・".join(kinds)
                                   + "の最初からの再実行ができません: " + reason)
            # 途中から再開する失敗件（rerun_failed に含まれない失敗件）を含む場合は、
            # リクエストの reset_failed の有無によらず --reset-failed を付ける
            # （付けないとハーネスがスキップするため）。含まない場合は付けない
            # （他の失敗件まで戻さないため。最初から再実行の失敗件は --force-items
            # だけで実行対象になるので --reset-failed は不要）。
            reset_failed = any(by_num[n]["status"] == "failed"
                               and n not in rerun_failed for n in numbers)
            estimate = estimate_credits(payload["estimate"], len(numbers))

            target_name = (cfg.get("target") or {}).get("name")
            cmd = [sys.executable, self.script,
                   "--items", ",".join(str(n) for n in numbers)]
            if reset_failed:
                cmd.append("--reset-failed")
            if force:
                cmd += ["--force-items", ",".join(str(n) for n in force)]
            if target_name:
                cmd += ["--target", target_name]
            # AI サービスは常に明示して渡す（config の既定と食い違わないように）
            cmd += ["--backend", backend]
            header = (f"webui run start {{started_at}} target={_fmt_braces(target_name)} items="
                      f"{','.join(str(n) for n in numbers)}"
                      f"{' --reset-failed' if reset_failed else ''}"
                      + (f" --force-items {','.join(str(n) for n in force)}"
                         if force else "")
                      + f" --backend {backend}")
            backend_info = {"backend": backend,
                            "backend_label": B.LABELS[backend],
                            "unit": B.unit_of(backend),
                            "unit_label": B.unit_label(backend)}
            info = self._launch(cfg, cmd, header, {
                "kind": "run",
                "target": target_name,
                "items": numbers,
                "reset_failed": reset_failed,
                "force_items": force,
                "rerun_failed": rerun_failed,
                "estimate_credits": estimate,
                **backend_info,
            })
            return {"started": True, "kind": "run", "target": target_name,
                    "items": numbers,
                    "reset_failed": reset_failed,
                    "force_items": force,
                    "rerun_failed": rerun_failed,
                    "estimate_credits": estimate,
                    **backend_info,
                    "started_at": info["started_at"]}

    def start_fetch(self, cfg: dict) -> dict:
        """取得のみ（--fetch-only --check-updates）を子プロセスで起動する（#43）。"""
        with self.lock:
            if self._active():
                raise RunError(409, self._busy_message())
            reason = fetch_unavailable_reason(cfg)
            if reason:
                raise RunError(400, "取得できません: " + reason)
            if not github_auth_available():
                raise RunError(400, "GITHUB_TOKEN が未設定です。Web UI を起動するターミナルで"
                                    "環境変数 GITHUB_TOKEN を設定してから起動し直してください")
            target_name = (cfg.get("target") or {}).get("name")
            cmd = [sys.executable, self.script, "--fetch-only", "--check-updates"]
            if target_name:
                cmd += ["--target", target_name]
            info = self._launch(cfg, cmd,
                                "webui fetch start {started_at} target="
                                + _fmt_braces(target_name)
                                + " --fetch-only --check-updates",
                                {"kind": "fetch", "target": target_name, "items": [],
                                 "reset_failed": False,
                                 "force_items": [], "estimate_credits": 0.0})
            return {"started": True, "kind": "fetch", "target": target_name,
                    "started_at": info["started_at"]}

    def _busy_message(self) -> str:
        name = self.info.get("target") if self.info else None
        suffix = f"（対象: {name}）" if name else ""
        if self.info and self.info.get("kind") == "fetch":
            return "取得中です" + suffix + "。完了してから再度実行してください"
        return "実行中です" + suffix + "。完了してから再度実行してください"

    def _launch(self, cfg: dict, cmd: list[str], header: str, extra: dict) -> dict:
        """子プロセスを起動して self.info を設定する（self.lock 保持中に呼ぶ）。"""
        runs_dir = H.default_runs_dir(cfg)
        os.makedirs(runs_dir, exist_ok=True)
        log_path = os.path.join(runs_dir, RUN_LOG_NAME)
        runlog_path = os.path.join(runs_dir, "run-log.jsonl")
        # 環境変数は親から引き継ぐ（GITHUB_TOKEN は取得に必要。Copilot CLI
        # への継承除外は copilot_runner 側で処理済み）。出力をログへ逐次
        # 書かせるため、バッファリング無効と UTF-8 出力だけ追加する。
        env = dict(os.environ)
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        started_at = now_iso()
        try:
            logf = open(log_path, "ab")
        except OSError as e:
            raise RunError(500, f"ログファイルを開けませんでした: {e}")
        try:
            logf.write(("\n===== " + header.format(started_at=started_at)
                        + (" (差し替えスクリプト)" if self.overridden else "")
                        + " =====\n").encode("utf-8"))
            logf.flush()
            log_offset = logf.tell()
            proc = subprocess.Popen(
                cmd, cwd=HERE, env=env, stdin=subprocess.DEVNULL,
                stdout=logf, stderr=subprocess.STDOUT, shell=False)
        except OSError as e:
            logf.close()
            raise RunError(500, f"ハーネスを起動できませんでした: {e}")
        self.info = dict(extra)
        self.info.update({
            "started_at": started_at,
            "started_mono": time.monotonic(),
            "finished_at": None,
            "elapsed_sec": None,
            "exit_code": None,
            "pid": proc.pid,
            "log_path": log_path,
            "log_offset": log_offset,
            "runlog_path": runlog_path,
            "runlog_offset": _file_size(runlog_path),
            "state_path": os.path.join(runs_dir, "state.json"),
        })
        threading.Thread(target=self._watch, args=(proc, logf, self.info),
                         daemon=True).start()
        return self.info

    def _watch(self, proc: subprocess.Popen, logf, info: dict) -> None:
        code = proc.wait()
        finished_at = now_iso()
        try:
            kind = "fetch" if info.get("kind") == "fetch" else "run"
            logf.write((f"===== webui {kind} end {finished_at} exit={code} =====\n")
                       .encode("utf-8"))
            logf.close()
        except OSError:
            pass
        with self.lock:
            info["finished_at"] = finished_at
            info["elapsed_sec"] = round(time.monotonic() - info["started_mono"], 1)
            info["exit_code"] = code

    def _progress(self, info: dict) -> tuple[int | None, set[int], str]:
        """ログから現在の対象と処理済みの件を読む。"""
        text = _read_from(info["log_path"], info["log_offset"], 1024 * 1024)
        seen = [int(m.group(3)) for m in PROGRESS_RE.finditer(text)]
        current = seen[-1] if seen else None
        processed = set(seen[:-1])
        return current, processed, text

    def overlay(self, payload: dict) -> None:
        """実行中の対象を一覧上「実行中」にする（設計 §4）。"""
        with self.lock:
            info = dict(self.info) if self._active() else None
        if info is None or info.get("kind") == "fetch":
            return
        # 実行中の対象と別の対象の一覧には重ねない（#49）
        if info.get("target") != (payload.get("target") or {}).get("name"):
            return
        current, processed, _ = self._progress(info)
        targets = set(info["items"])
        forced = set(info.get("force_items") or [])
        for issue in payload["issues"]:
            n = issue["number"]
            if n not in targets:
                continue
            # 完了済みは対象外。ただし強制再実行の件は、処理が終わるまでは
            # （state 上まだ done でも）実行中として表示する
            if issue["status"] == "done" and (
                    n not in forced or (n in processed and n != current)):
                continue
            if n == current or n not in processed:
                issue["status"] = "running"
                issue["status_label"] = STATUS_LABELS["running"]
                issue["run_note"] = "処理中" if n == current else "待機中"

    def status(self) -> dict:
        with self.lock:
            info = dict(self.info) if self.info is not None else None
        base = {"harness_override": self.overridden,
                "target": info.get("target") if info else None}
        if info is None:
            base.update({"running": False, "result": "idle", "items": [],
                         "started_at": None, "finished_at": None,
                         "exit_code": None, "log_tail": ""})
            return base
        running = info["exit_code"] is None
        if info.get("kind") == "fetch":
            return self._fetch_status(base, info, running)
        current, _processed, text = self._progress(info)
        lines = text.splitlines()[-LOG_TAIL_LINES:]
        roles_done: list[str] = []
        current_stage = None
        if current is not None:
            try:
                with open(info["state_path"], encoding="utf-8") as f:
                    rec = (json.load(f).get("items") or {}).get(str(current)) or {}
                roles = rec.get("roles") or {}
                roles_done = [r for r in ROLE_ORDER
                              if isinstance(roles.get(r), dict) and roles[r].get("ok")]
                current_stage = STAGE_LABELS.get(rec.get("status"))
            except (OSError, json.JSONDecodeError, AttributeError):
                pass
        code = info["exit_code"]
        if running:
            result, message = "running", "実行中"
            elapsed = round(time.monotonic() - info["started_mono"], 1)
        else:
            result = "success" if code == 0 else "error"
            message = EXIT_MESSAGES.get(code, f"異常終了しました（終了コード {code}）")
            elapsed = info["elapsed_sec"]
        base.update({
            "kind": "run",
            "running": running,
            "result": result,
            "message": message,
            "items": info["items"],
            "reset_failed": info["reset_failed"],
            "force_items": info.get("force_items") or [],
            "rerun_failed": info.get("rerun_failed") or [],
            "estimate_credits": info["estimate_credits"],
            "started_at": info["started_at"],
            "finished_at": info["finished_at"],
            "elapsed_sec": elapsed,
            "exit_code": code,
            "pid": info["pid"],
            "current_item": current,
            "current_stage": current_stage,
            "roles_done": roles_done,
            "roles_done_labels": [ROLE_LABELS[r] for r in roles_done],
            # 今回の消費は実行した AI サービスの行だけ・その単位で数える（#51）
            "backend": info.get("backend", "copilot"),
            "backend_label": info.get("backend_label", B.LABELS["copilot"]),
            "unit": info.get("unit", "credits"),
            "unit_label": info.get("unit_label", "credits"),
            "session_cost": _sum_credits_from(info["runlog_path"],
                                              info["runlog_offset"],
                                              info.get("backend", "copilot")),
            "session_credits": _sum_credits_from(info["runlog_path"],
                                                 info["runlog_offset"]),
            "log_file": RUN_LOG_NAME,
            "log_tail": _redact("\n".join(lines)),
        })
        return base

    def _fetch_status(self, base: dict, info: dict, running: bool) -> dict:
        """取得（kind=fetch）の状態。結果はハーネスの結果行から読む。"""
        text = _read_from(info["log_path"], info["log_offset"], 1024 * 1024)
        result_obj = None
        for line in text.splitlines():
            if line.startswith(H.FETCH_RESULT_PREFIX):
                try:
                    obj = json.loads(line[len(H.FETCH_RESULT_PREFIX):])
                    if isinstance(obj, dict):
                        result_obj = obj
                except json.JSONDecodeError:
                    pass
        tail = [ln for ln in text.splitlines()
                if not ln.startswith(H.FETCH_RESULT_PREFIX)][-LOG_TAIL_LINES:]
        code = info["exit_code"]
        if running:
            result, message = "running", "取得中"
            elapsed = round(time.monotonic() - info["started_mono"], 1)
        else:
            result = "success" if code == 0 else "error"
            message = FETCH_EXIT_MESSAGES.get(code, f"異常終了しました（終了コード {code}）")
            elapsed = info["elapsed_sec"]
            if code != 0 and result_obj and result_obj.get("error"):
                message = str(result_obj["error"])
        if result_obj is not None:
            result_obj = json.loads(_redact(json.dumps(result_obj, ensure_ascii=False)))
            message = _redact(message)
        base.update({
            "kind": "fetch",
            "running": running,
            "result": result,
            "message": message,
            "items": [],
            "reset_failed": False,
            "force_items": [],
            "estimate_credits": 0.0,
            "started_at": info["started_at"],
            "finished_at": info["finished_at"],
            "elapsed_sec": elapsed,
            "exit_code": code,
            "pid": info["pid"],
            "current_item": None,
            "fetch_result": result_obj,
            "log_file": RUN_LOG_NAME,
            "log_tail": _redact("\n".join(tail)),
        })
        return base


def _fmt_braces(text) -> str:
    """str.format に渡すヘッダ文字列に埋め込む値の { } を逃がす。"""
    return str(text).replace("{", "{{").replace("}", "}}")


RUNS: RunManager | None = None


INDEX_HTML = """<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>issue 要約状況</title>
<style>
body { font-family: sans-serif; margin: 1.5em; color: #222; }
header p { margin: 0.2em 0; color: #555; }
.target-bar { margin: 0.2em 0 0.4em; }
.target-bar[hidden] { display: none; }
.target-bar select { font-size: 1em; padding: 0.2em 0.4em; max-width: 40em; }
.filters button { margin-right: 0.4em; padding: 0.3em 0.9em; cursor: pointer; }
.filters button.active { font-weight: bold; }
table { border-collapse: collapse; margin-top: 1em; width: 100%; }
th, td { border-bottom: 1px solid #ddd; padding: 0.4em 0.6em; text-align: left;
         vertical-align: top; }
.badge { border-radius: 0.6em; color: #fff; padding: 0.1em 0.7em;
         font-size: 0.85em; white-space: nowrap; }
.badge.done { background: #2e7d32; }
.badge.failed { background: #c62828; }
.badge.pending { background: #757575; }
.badge.stale { background: #e65100; margin-left: 0.3em; }
.fetch-bar { margin-top: 0.6em; }
.fetch-bar button { padding: 0.3em 0.9em; cursor: pointer; }
#update-check { color: #555; }
#run-detail .warn, #run-panel .warn { color: #b26a00; }
.sub { color: #666; font-size: 0.85em; }
.warning { background: #fff3cd; border: 1px solid #e0c36a; padding: 0.6em 1em;
           margin-top: 1em; }
.note { color: #666; font-size: 0.85em; margin-top: 1em; }
.artifacts a { display: inline-block; margin: 0 0.3em 0.2em 0; padding: 0.1em 0.5em;
               font-size: 0.85em; border: 1px solid #999; border-radius: 0.2em;
               background: #f5f5f5; color: #222; text-decoration: none; }
.artifacts a:hover { background: #e8e8e8; }
a.issue-link { color: #0b57d0; }
.title-ja { color: #666; font-size: 0.85em; margin-top: 0.15em; }
.badge.running { background: #1565c0; animation: blink 1.2s ease-in-out infinite; }
@keyframes blink { 50% { opacity: 0.45; } }
.selection { margin-top: 0.8em; }
.selection button { margin-right: 0.4em; padding: 0.3em 0.9em; cursor: pointer; }
#run-btn { font-weight: bold; }
#selection-info { margin-left: 0.6em; }
.mock { background: #ede7f6; border: 1px solid #9575cd; padding: 0.6em 1em;
        margin-top: 1em; }
#run-panel { margin-top: 1em; border: 1px solid #90caf9; background: #e3f2fd;
             padding: 0.6em 1em; }
#run-panel[hidden] { display: none; }
#run-panel.success { border-color: #81c784; background: #e8f5e9; }
#run-panel.error { border-color: #e57373; background: #ffebee; }
#run-panel p { margin: 0.2em 0; }
#run-log { margin: 0.4em 0 0; padding: 0.6em; max-height: 40vh; overflow: auto;
           background: #fff; border: 1px solid #ccc; white-space: pre-wrap;
           word-break: break-word; font-family: monospace; font-size: 0.85em; }
#run-error { color: #c62828; margin-top: 0.5em; }
#confirm-overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.4);
                   display: flex; align-items: center; justify-content: center; }
#confirm-overlay[hidden] { display: none; }
#confirm-box { background: #fff; padding: 1.2em 1.5em; max-width: 36em;
               width: 90%; border-radius: 0.4em; max-height: 85vh; overflow: auto; }
#confirm-box .warn { color: #b26a00; }
#failed-mode { margin: 0.6em 0; border: 1px solid #ccc; border-radius: 0.3em; }
#failed-mode label.mode { display: block; margin: 0.2em 0; cursor: pointer; }
#failed-mode-picks label.mode { display: inline-block; margin-right: 1em; }
#confirm-box .actions { margin-top: 1em; text-align: right; }
#confirm-box .actions button { margin-left: 0.5em; padding: 0.4em 1.2em; cursor: pointer; }
</style>
</head>
<body>
<header>
<h1>issue 要約状況</h1>
<div class="target-bar" id="target-bar" hidden>
<label for="target-select">対象：</label>
<select id="target-select"></select>
<span class="sub" id="target-lock-note"></span>
</div>
<div class="target-bar" id="backend-bar">
<label for="backend-select">AI サービス：</label>
<select id="backend-select">
<option value="copilot">GitHub Copilot</option>
<option value="claude">Claude Code</option>
</select>
<span class="sub" id="backend-lock-note"></span>
</div>
<p id="target"></p>
<p id="credits"></p>
<p id="credits-other" class="sub"></p>
<p id="update-check"></p>
</header>
<div class="fetch-bar">
<button id="fetch-btn" type="button">issue を取得…</button>
<span class="sub">GitHub から未取得の issue を取得し、完了済み件の更新をチェックします（AI サービスは使わず、credits・USD とも消費しません）</span>
</div>
<div id="mock-banner" class="mock" hidden>検証モード：環境変数
WEBUI_HARNESS_SCRIPT で指定したスクリプトがハーネスの代わりに起動されます。</div>
<section id="run-panel" hidden>
<p><strong id="run-headline"></strong></p>
<p id="run-detail"></p>
<details id="run-log-box"><summary>ログ末尾（<span id="run-log-name"></span>）</summary>
<pre id="run-log"></pre></details>
</section>
<div class="filters" id="filters">
<button data-filter="all" class="active">すべて</button>
<button data-filter="pending">未要約</button>
<button data-filter="failed">失敗</button>
<button data-filter="done">完了</button>
<button data-filter="stale">更新あり</button>
<button id="reload">再読み込み</button>
</div>
<div class="selection">
<button id="select-all" type="button">未要約・失敗をすべて選択</button>
<button id="select-none" type="button">選択解除</button>
<button id="run-btn" type="button" disabled>選択した件を要約実行…</button>
<span id="selection-info"></span>
<div id="run-error"></div>
</div>
<div id="warnings"></div>
<table>
<thead><tr><th></th><th>番号</th><th>タイトル</th><th>状態</th><th>verdict</th>
<th id="cost-head">消費 credits</th><th>成果物</th></tr></thead>
<tbody id="rows"></tbody>
</table>
<p class="note">成果物名を押すと、別タブで本文を表示します（.md はテキスト／プレビュー切替あり）。
番号・タイトルのリンクは元の GitHub issue を別タブで開きます。</p>
<p class="note">「更新あり」は、取得時の更新チェックで GitHub 側の issue が手元の取得時点より
後に更新されていた完了済み件です（表示は次回の取得まで残ります）。選択して実行すると、
issue を再取得し、成果物を上書きして最初から（翻訳から）再実行します。</p>
<p class="note">「成果物から判定」は、state.json に完了の記録が無い（clone 直後など）が
final.md があるため完了とみなした件です。verdict・消費 credits は不明のため空欄です。</p>
<p class="note">注：ターミナルから直接ハーネスを起動した場合の「実行中」は
この画面では検出できません。実行中のキャンセルは画面からはできません
（止める場合は Web UI を起動したターミナル側でプロセスを止めてください）。</p>
<div id="confirm-overlay" hidden>
<div id="confirm-box" role="dialog" aria-modal="true" aria-labelledby="confirm-title">
<h2 id="confirm-title">要約の実行確認</h2>
<div id="confirm-body"></div>
<div class="actions">
<button id="confirm-cancel" type="button">キャンセル</button>
<button id="confirm-ok" type="button"><strong id="confirm-ok-label">実行する</strong></button>
</div>
</div>
</div>
<script>
"use strict";
const RUN_TOKEN = "__WEBUI_RUN_TOKEN__";
let allIssues = [];
let currentFilter = "all";
let selected = new Set();
let estimate = {per_item: 40, preflight: 7, basis: ""};
let budget = {total: 0, warn: null, stop: null};
let runActive = false;
let pollTimer = null;
let loadSeq = 0;
let confirmAction = null;
let fetchAvailable = true;
// 対象（#49）。currentTarget は選択中の name、targetList は設定済みの対象
const TARGET_KEY = "webui.target";
let currentTarget = null;
let targetList = [];
let followedRun = false;
// AI サービス（#51）。選択は localStorage に記憶する。未記憶なら config の既定
const BACKEND_KEY = "webui.backend";
const BACKEND_LABELS = {copilot: "GitHub Copilot", claude: "Claude Code"};
const BACKEND_UNITS = {copilot: "credits", claude: "USD"};
let currentBackend = null;
let defaultBackend = "copilot";
let totals = {};
(function () {
  let saved = null;
  try { saved = localStorage.getItem(BACKEND_KEY); } catch (e) {}
  if (saved && BACKEND_LABELS[saved]) currentBackend = saved;
})();
function backendOrDefault() { return currentBackend || defaultBackend; }
function rememberBackend() {
  try { localStorage.setItem(BACKEND_KEY, currentBackend); } catch (e) {}
}
// 単位つきの金額表示。USD は $ 付き（累計・今回の消費は4桁、概算は2桁）
function fmtCost(v, backend, digits) {
  const n = Number(v || 0);
  if (backend === "claude") return "$" + n.toFixed(digits == null ? 4 : digits);
  return n.toFixed(digits == null ? 2 : digits) + " credits";
}
function renderBackendSelect() {
  const sel = document.getElementById("backend-select");
  sel.value = backendOrDefault();
  sel.disabled = runActive;
  document.getElementById("backend-lock-note").textContent =
    runActive ? "（実行中・取得中は切り替えできません）" : "";
  document.getElementById("cost-head").textContent =
    "消費 " + BACKEND_UNITS[backendOrDefault()];
}
function switchBackend(name) {
  if (runActive || !BACKEND_LABELS[name] || name === backendOrDefault()) {
    renderBackendSelect(); return;
  }
  currentBackend = name;
  rememberBackend();
  render();
  tick();
}
// API の URL に対象指定を付ける（未確定のときは付けない＝サーバ側で先頭の対象）
function withTarget(url) {
  if (currentTarget == null) return url;
  return url + (url.indexOf("?") < 0 ? "?" : "&") +
         "target=" + encodeURIComponent(currentTarget);
}
function targetNames() { return targetList.map(function (t) { return t.name; }); }
function renderTargetSelect() {
  const bar = document.getElementById("target-bar");
  const sel = document.getElementById("target-select");
  // 対象が1件だけのときはリストボックスを出さない（下の「対象:」行で分かるため）
  bar.hidden = targetList.length <= 1;
  const names = targetNames();
  const current = Array.from(sel.options).map(function (o) { return o.value; });
  if (current.join("\\n") !== names.join("\\n")) {
    sel.innerHTML = "";
    for (const t of targetList) {
      const o = document.createElement("option");
      o.value = t.name;
      o.textContent = t.name;
      sel.appendChild(o);
    }
  }
  if (currentTarget != null) sel.value = currentTarget;
  sel.disabled = runActive;
  document.getElementById("target-lock-note").textContent =
    runActive ? "（実行中・取得中は切り替えできません）" : "";
  renderBackendSelect();
}
function rememberTarget() {
  try { localStorage.setItem(TARGET_KEY, currentTarget); } catch (e) {}
}
// 設定済みの対象を読み、記憶した対象を復元する（設定から消えていれば先頭）
async function loadTargets() {
  const res = await fetch("/api/targets");
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
  applyTargetList(data.targets || []);
}
function applyTargetList(list) {
  targetList = list;
  const names = targetNames();
  if (currentTarget == null) {
    let saved = null;
    try { saved = localStorage.getItem(TARGET_KEY); } catch (e) {}
    currentTarget = saved;
  }
  if (names.indexOf(currentTarget) < 0) {
    currentTarget = names.length ? names[0] : null;
    if (currentTarget != null) rememberTarget();
    selected.clear();
  }
  renderTargetSelect();
}
function switchTarget(name) {
  if (runActive || name === currentTarget) { renderTargetSelect(); return; }
  currentTarget = name;
  rememberTarget();
  selected.clear();
  allIssues = [];
  render();
  tick();
}
// 更新ありの完了済み件（選ぶと再取得して最初から再実行）
function isRerun(issue) {
  return issue.status === "done" && issue.stale === true;
}
function selectable(issue) {
  return !runActive && (issue.status === "pending" || issue.status === "failed" ||
                        isRerun(issue));
}
function estimateFor(n) {
  if (n <= 0) return 0;
  return Math.round((estimate.per_item * n + estimate.preflight) * 100) / 100;
}
// 概算の表示（単位は概算を計算した AI サービスのもの）
function fmtEstimate(v) {
  const b = estimate.backend || backendOrDefault();
  return b === "claude" ? fmtCost(v, b, 2) : fmtCost(v, b, 1);
}
function updateSelectionInfo() {
  const n = selected.size;
  document.getElementById("selection-info").textContent =
    "選択 " + n + " 件 / 概算 約 " + fmtEstimate(estimateFor(n)) +
    "（" + (BACKEND_LABELS[estimate.backend] || "") + "。1件あたり " +
    fmtEstimate(estimate.per_item) + "：" + estimate.basis +
    "、事前確認分 " + fmtEstimate(estimate.preflight) + "）";
  const btn = document.getElementById("run-btn");
  btn.disabled = runActive || n === 0;
  document.getElementById("select-all").disabled = runActive;
  document.getElementById("fetch-btn").disabled = runActive || !fetchAvailable;
  renderTargetSelect();
}
function fmtElapsed(sec) {
  if (sec == null) return "";
  const s = Math.floor(sec);
  const m = Math.floor(s / 60);
  return m + "分" + String(s % 60).padStart(2, "0") + "秒";
}
function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
    return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;",
            "'": "&#39;"}[c];
  });
}
function render() {
  const rows = document.getElementById("rows");
  rows.innerHTML = "";
  for (const issue of allIssues) {
    if (currentFilter === "stale") { if (!isRerun(issue)) continue; }
    else if (currentFilter !== "all" && issue.status !== currentFilter) continue;
    const tr = document.createElement("tr");
    let sub = "";
    if (issue.run_note) sub = '<div class="sub">' + esc(issue.run_note) + "</div>";
    if (issue.stage) sub += '<div class="sub">' + esc(issue.stage) + "</div>";
    else if (issue.status === "pending")
      sub += '<div class="sub">' + (issue.fetched ? "取得済み" : "未取得") + "</div>";
    if (issue.failure_reason)
      sub += '<div class="sub">' + esc(issue.failure_reason) + "</div>";
    // 成果物（final.md）から判定した完了は、バッジは「完了」のまま注記で区別する
    if (issue.done_source === "artifact")
      sub += '<div class="sub" title="' + esc(issue.status_note || "") +
             '">成果物から判定</div>';
    else if (issue.status_note)
      sub += '<div class="sub">' + esc(issue.status_note) + "</div>";
    const badgeTitle = issue.done_source === "artifact" && issue.status_note
      ? ' title="' + esc(issue.status_note) + '"' : "";
    const can = selectable(issue);
    const url = issueUrl(issue);
    const numHtml = "#" + issue.number;
    const titleHtml = esc(issue.title || "");
    // 日本語タイトル（translated.md の先頭 H1）は原文の下に小さく併記する。
    // リンクは原文タイトル側だけ（リンク先は英語の元 issue のため）
    const titleJaHtml = issue.title_ja
      ? '<div class="title-ja" lang="ja">' + esc(issue.title_ja) + "</div>" : "";
    tr.innerHTML =
      '<td><input type="checkbox" class="pick" data-number="' + issue.number +
        '"' + (can ? "" : " disabled") +
        (can && selected.has(issue.number) ? " checked" : "") +
        ' aria-label="#' + issue.number + ' を選択"></td>' +
      "<td>" + (url ? linkTo(url, numHtml) : numHtml) + "</td>" +
      "<td>" + (url && titleHtml ? linkTo(url, titleHtml) : titleHtml) +
        titleJaHtml + "</td>" +
      '<td><span class="badge ' + issue.status + '"' + badgeTitle + ">" +
        esc(issue.status_label) + "</span>" + staleBadge(issue) + sub + "</td>" +
      "<td>" + esc(issue.verdict || "") + "</td>" +
      "<td>" + costCell(issue) + "</td>";
    const td = document.createElement("td");
    td.className = "artifacts";
    const arts = issue.artifacts || {};
    for (const name of ARTIFACT_ORDER) {
      if (!arts[name]) continue;
      // 別タブの表示ページ（GET /artifact?num=&name=）を開く
      const a = document.createElement("a");
      // 対象も引き継ぐ（#49）
      a.href = withTarget("/artifact?num=" + encodeURIComponent(issue.number) +
                          "&name=" + encodeURIComponent(name));
      a.target = "_blank";
      a.rel = "noopener";
      a.textContent = name;
      td.appendChild(a);
    }
    tr.appendChild(td);
    rows.appendChild(tr);
  }
}
const ARTIFACT_ORDER = ["final.md", "translated.md", "review.json",
                        "plan.md", "draft.md"];
// 件の消費は選択中の AI サービスの値・単位で出す（#51）
function costCell(issue) {
  const b = backendOrDefault();
  let v = (issue.costs || {})[b];
  if (v === undefined && b === "copilot") v = issue.credits;
  if (v == null) return "";
  return b === "claude" ? "$" + Number(v).toFixed(4) : Number(v).toFixed(2);
}
function fmtTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d.getTime()) ? String(iso) : d.toLocaleString();
}
function staleBadge(issue) {
  if (!isRerun(issue)) return "";
  const tip = "GitHub 側の更新: " + fmtTime(issue.remote_updated_at);
  return '<span class="badge stale" title="' + esc(tip) + '">更新あり</span>' +
         '<div class="sub">' + esc(tip) + "</div>";
}
// 元 issue の URL。サーバが組み立てたものを、念のため形を確かめてから使う
const ISSUE_URL_RE = /^https:\\/\\/github\\.com\\/[A-Za-z0-9_.-]+\\/[A-Za-z0-9_.-]+\\/issues\\/[0-9]+$/;
function issueUrl(issue) {
  return (typeof issue.url === "string" && ISSUE_URL_RE.test(issue.url)) ? issue.url : null;
}
// innerHtml はエスケープ済みの HTML を渡すこと
function linkTo(url, innerHtml) {
  return '<a class="issue-link" href="' + esc(url) +
         '" target="_blank" rel="noopener">' + innerHtml + "</a>";
}
async function load() {
  const seq = ++loadSeq;
  const requested = currentTarget;
  const requestedBackend = currentBackend;
  let url = withTarget("/api/issues");
  if (currentBackend)
    url += (url.indexOf("?") < 0 ? "?" : "&") + "backend=" + encodeURIComponent(currentBackend);
  const res = await fetch(url);
  const data = await res.json();
  if (seq !== loadSeq) return;  // 後から始まった読み込みを優先する
  if (!res.ok && res.status === 400 && data.code === "backend" && currentBackend) {
    // 記憶していたサービス名が不正：記憶を消して既定で読み直す
    currentBackend = null;
    try { localStorage.removeItem(BACKEND_KEY); } catch (e) {}
    return load();
  }
  if (!res.ok) {
    if (res.status === 400 && data.code === "target") {
      // 選択中の対象が設定から消えた：対象一覧を読み直して先頭に戻す
      currentTarget = null;
      try { localStorage.removeItem(TARGET_KEY); } catch (e) {}
      await loadTargets();
      if (currentTarget != null && currentTarget !== requested) return load();
    }
    document.getElementById("warnings").textContent = data.error || ("HTTP " + res.status);
    return;
  }
  if (Array.isArray(data.targets)) applyTargetList(data.targets);
  if (currentTarget !== requested) return load();  // 設定変更で対象が変わった
  const t = data.target || {};
  document.getElementById("target").textContent =
    "対象: " + (t.name ? t.name + "（" : "") +
    [t.owner, t.repo, t.milestone, t.state].filter(Boolean).join(" / ") +
    (t.name ? "）" : "");
  if (currentBackend !== requestedBackend) return load();  // 読み込み中に切り替えた
  if (data.default_backend) defaultBackend = data.default_backend;
  // 累計は選択中の AI サービスの値・単位で出し、もう一方は参考として小さく出す
  // （単位が違うので合計しない。#51）
  const shown = data.backend || backendOrDefault();
  totals = data.totals || {};
  const t0 = totals[shown];
  if (t0) {
    document.getElementById("credits").textContent =
      "累積（" + t0.label + "）: " + fmtCost(t0.total, shown) +
      "（warn " + fmtCost(t0.warn, shown, shown === "claude" ? 2 : 0) +
      " / stop " + fmtCost(t0.stop, shown, shown === "claude" ? 2 : 0) + "）";
    budget = {total: t0.total, warn: t0.warn, stop: t0.stop};
  } else {
    document.getElementById("credits").textContent =
      "累積 credits: " + data.total_credits.toFixed(2) +
      "（warn " + data.budget_warn_credits +
      " / stop " + data.budget_stop_credits + "）";
    budget = {total: data.total_credits, warn: data.budget_warn_credits,
              stop: data.budget_stop_credits};
  }
  const others = Object.keys(totals).filter(function (b) { return b !== shown; });
  document.getElementById("credits-other").textContent = others.length
    ? "参考: " + others.map(function (b) {
        return totals[b].label + " の累積 " + fmtCost(totals[b].total, b);
      }).join(" / ") + "（単位が違うため合算しません）"
    : "";
  if (data.estimate) estimate = data.estimate;
  renderBackendSelect();
  fetchAvailable = data.fetch_available !== false;
  const uc = data.update_check;
  document.getElementById("update-check").textContent = uc
    ? "最終更新チェック: " + fmtTime(uc.checked_at) + "（更新あり " + uc.stale_count + " 件）"
    : "最終更新チェック: 未実施（「issue を取得」で実行されます）";
  const w = document.getElementById("warnings");
  w.innerHTML = "";
  for (const msg of data.warnings || []) {
    const div = document.createElement("div");
    div.className = "warning";
    div.textContent = msg;
    w.appendChild(div);
  }
  allIssues = data.issues || [];
  // 選択できなくなった件（完了・実行中になった等）は選択から外す
  const ok = new Set(allIssues.filter(selectable).map(function (i) { return i.number; }));
  for (const n of Array.from(selected)) if (!ok.has(n)) selected.delete(n);
  render();
  updateSelectionInfo();
}
document.getElementById("rows").addEventListener("change", function (e) {
  const cb = e.target.closest("input.pick");
  if (!cb) return;
  const n = Number(cb.dataset.number);
  if (cb.checked) selected.add(n); else selected.delete(n);
  updateSelectionInfo();
});
document.getElementById("select-all").addEventListener("click", function () {
  for (const i of allIssues) if (selectable(i)) selected.add(i.number);
  render();
  updateSelectionInfo();
});
document.getElementById("select-none").addEventListener("click", function () {
  selected.clear();
  render();
  updateSelectionInfo();
});
function selectedIssues() {
  return allIssues.filter(function (i) { return selected.has(i.number); });
}
function addLine(parent, text, cls) {
  const p = document.createElement("p");
  if (cls) p.className = cls;
  p.textContent = text;
  parent.appendChild(p);
}
document.getElementById("run-btn").addEventListener("click", function () {
  const picks = selectedIssues();
  if (!picks.length || runActive) return;
  const est = estimateFor(picks.length);
  const failed = picks.filter(function (i) { return i.status === "failed"; });
  const reruns = picks.filter(isRerun);
  const otherFailed = allIssues.filter(function (i) {
    return i.status === "failed" && !selected.has(i.number);
  });
  const body = document.getElementById("confirm-body");
  body.innerHTML = "";
  const be = backendOrDefault();
  addLine(body, "対象: " + currentTarget);
  addLine(body, "AI サービス: " + BACKEND_LABELS[be] + "（単位 " + BACKEND_UNITS[be] + "）");
  addLine(body, "選択 " + picks.length + " 件: " +
          picks.map(function (i) { return "#" + i.number; }).join(", "));
  addLine(body, "概算 約 " + fmtEstimate(est) + "（目安。1件あたり " +
          fmtEstimate(estimate.per_item) + "：" + estimate.basis +
          " × " + picks.length + " 件 ＋ 事前確認分 " + fmtEstimate(estimate.preflight) + "）");
  if (be === "claude")
    addLine(body, "この操作は Claude Code を使います（ログイン済みのサブスクリプション。" +
            "消費は API 料金換算の USD 概算で表示します。実際の請求額ではありませんが、" +
            "利用上限に数えられます）。「実行する」を押すまで何も起動しません。");
  else
    addLine(body, "この操作は GitHub Copilot の credits を消費します。「実行する」を押すまで何も起動しません。");
  if (reruns.length) {
    addLine(body, "更新ありの完了済み件 " +
            reruns.map(function (i) { return "#" + i.number; }).join(", ") +
            " は、issue を GitHub から再取得したうえで、既存の成果物（final.md・translated.md 等）を" +
            "上書きして最初から（翻訳から）再実行します（--force-items）。元の成果物は残りません。" +
            "再取得には GITHUB_TOKEN が必要です。", "warn");
  }
  failedRerunPick = [];
  if (failed.length) renderFailedMode(body, failed, otherFailed);
  if (budget.stop != null && budget.total + est > budget.stop)
    addLine(body, "警告：累積 " + fmtCost(budget.total, be) + " ＋ 概算 " + fmtEstimate(est) +
            " が予算ガード（" + BACKEND_LABELS[be] + "）の stop " + fmtCost(budget.stop, be, 2) +
            " を超えます。途中で停止し、残りは未要約のまま残る可能性があります。", "warn");
  else if (budget.warn != null && budget.total + est > budget.warn)
    addLine(body, "注意：累積と概算の合計が予算ガード（" + BACKEND_LABELS[be] + "）の warn " +
            fmtCost(budget.warn, be, 2) + " を超えます。", "warn");
  openConfirm("要約の実行確認", "実行する", startRun);
});
document.getElementById("fetch-btn").addEventListener("click", function () {
  if (runActive) return;
  const body = document.getElementById("confirm-body");
  body.innerHTML = "";
  addLine(body, "対象: " + currentTarget);
  addLine(body, "GitHub から対象 milestone の issue 一覧を取得し、未取得の issue を保存します" +
          "（取得済みの issue は取り直しません）。");
  addLine(body, "あわせて、完了済みの件について GitHub 側の更新をチェックし、" +
          "手元の取得時点より後に更新された件に「更新あり」を付けます。");
  addLine(body, "AI サービス（GitHub Copilot / Claude Code）は使いません（GitHub API のみ使います。" +
          "credits・USD とも消費しません）。");
  addLine(body, "GitHub トークン（環境変数 GITHUB_TOKEN。Web UI を起動したターミナルで設定）が必要です。",
          "warn");
  openConfirm("issue の取得確認", "取得する", startFetch);
});
// 失敗件の再実行方法（#57）。確認ダイアログで選んだ「最初から再実行」の件番号。
// 既定は空（＝従来どおり全件途中から再開）
let failedRerunPick = [];
function issueList(xs) {
  return xs.map(function (i) { return "#" + i.number; }).join(", ");
}
// 確認ダイアログの「失敗件の再実行方法」。失敗件を含む場合だけ呼ばれる
function renderFailedMode(body, failed, otherFailed) {
  const box = document.createElement("fieldset");
  box.id = "failed-mode";
  const legend = document.createElement("legend");
  legend.textContent = "失敗件 " + issueList(failed) + " の再実行方法";
  box.appendChild(legend);
  function radio(value, label, checked, disabled) {
    const lab = document.createElement("label");
    lab.className = "mode";
    const r = document.createElement("input");
    r.type = "radio";
    r.name = "failed-mode";
    r.value = value;
    r.checked = checked;
    r.disabled = !!disabled;
    lab.appendChild(r);
    lab.appendChild(document.createTextNode(" " + label));
    box.appendChild(lab);
    return r;
  }
  const resume = radio("resume", "途中から再開（既定。既存の成果物がある段階から続ける）", true);
  const scratch = radio("scratch", "最初から再実行（再取得して翻訳からやり直す）", false,
                        !fetchAvailable);
  if (!fetchAvailable)
    addLine(box, "最初から再実行には issue の再取得が必要なため、この対象では選べません" +
            "（自前取得モードではありません）。", "sub");
  // 失敗件が複数のときは、最初から再実行する件を個別に選べる（外した件は途中から再開）
  const picks = document.createElement("div");
  picks.id = "failed-mode-picks";
  const checks = [];
  if (failed.length > 1) {
    addLine(picks, "最初から再実行する失敗件（外した件は途中から再開）：");
    for (const i of failed) {
      const lab = document.createElement("label");
      lab.className = "mode";
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.value = String(i.number);
      cb.checked = true;
      lab.appendChild(cb);
      lab.appendChild(document.createTextNode(" #" + i.number));
      picks.appendChild(lab);
      checks.push(cb);
    }
  }
  box.appendChild(picks);
  const note = document.createElement("div");
  note.id = "failed-mode-note";
  box.appendChild(note);
  body.appendChild(box);
  function update() {
    const isScratch = scratch.checked;
    picks.hidden = !isScratch;
    failedRerunPick = !isScratch ? [] : failed.filter(function (i) {
      return checks.length === 0 ||
        checks.some(function (cb) { return cb.checked && Number(cb.value) === i.number; });
    }).map(function (i) { return i.number; });
    const scratchSet = new Set(failedRerunPick);
    const resumed = failed.filter(function (i) { return !scratchSet.has(i.number); });
    const redo = failed.filter(function (i) { return scratchSet.has(i.number); });
    note.innerHTML = "";
    if (resumed.length) {
      addLine(note, "失敗件 " + issueList(resumed) +
              " は途中から再開します（--reset-failed 付き。review.json 等の既存の成果物が" +
              "ある段階から続けるため、writer 等の前段は再実行されません）。", "warn");
      if (otherFailed.length)
        addLine(note, "注意：--reset-failed はハーネスの仕様上、選択していない失敗件 " +
                issueList(otherFailed) +
                " の状態も途中段階（未要約）に戻します（実行はされません）。", "warn");
    }
    if (redo.length)
      addLine(note, "失敗件 " + issueList(redo) + " は、issue を GitHub から再取得して" +
              "既存の成果物（translated.md・plan.md・draft.md・review.json・final.md 等）を" +
              "上書きし、翻訳からやり直します（--force-items）。元の成果物は残りません。" +
              "利用枠は途中再開と違い、1件分フルにかかります（翻訳から全役割を実行）。" +
              "再取得には GITHUB_TOKEN が必要です。", "warn");
  }
  resume.addEventListener("change", update);
  scratch.addEventListener("change", update);
  for (const cb of checks) cb.addEventListener("change", update);
  update();
}
function openConfirm(title, okLabel, action) {
  document.getElementById("confirm-title").textContent = title;
  document.getElementById("confirm-ok-label").textContent = okLabel;
  confirmAction = action;
  document.getElementById("confirm-overlay").hidden = false;
  document.getElementById("confirm-cancel").focus();
}
function closeConfirm() {
  document.getElementById("confirm-overlay").hidden = true;
}
document.getElementById("confirm-cancel").addEventListener("click", closeConfirm);
document.addEventListener("keydown", function (e) {
  if (e.key === "Escape") closeConfirm();
});
document.getElementById("confirm-ok").addEventListener("click", async function () {
  const action = confirmAction;
  confirmAction = null;
  closeConfirm();
  if (action) await action();
});
async function startFetch() {
  const errBox = document.getElementById("run-error");
  errBox.textContent = "";
  document.getElementById("fetch-btn").disabled = true;
  try {
    const res = await fetch(withTarget("/api/fetch"), {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-WebUI-Token": RUN_TOKEN},
      body: "{}"
    });
    let data = {};
    try { data = await res.json(); } catch (e) {}
    if (!res.ok)
      errBox.textContent = "取得を開始できませんでした（HTTP " + res.status + "）: " +
        (data.error || "");
  } catch (e) {
    errBox.textContent = "取得を開始できませんでした（" + e + "）";
  }
  await tick();
}
async function startRun() {
  const picks = selectedIssues();
  const errBox = document.getElementById("run-error");
  errBox.textContent = "";
  if (!picks.length) return;
  const items = picks.map(function (i) { return i.number; });
  const rerunFailed = picks.filter(function (i) {
    return i.status === "failed" && failedRerunPick.indexOf(i.number) >= 0;
  }).map(function (i) { return i.number; });
  // 途中から再開する失敗件が残る場合だけ reset_failed（サーバ側でも同じ判定をする）
  const resetFailed = picks.some(function (i) {
    return i.status === "failed" && rerunFailed.indexOf(i.number) < 0;
  });
  const rerunStale = picks.some(isRerun);
  document.getElementById("run-btn").disabled = true;
  try {
    const res = await fetch(withTarget("/api/run"), {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-WebUI-Token": RUN_TOKEN},
      body: JSON.stringify({items: items, reset_failed: resetFailed,
                            rerun_stale: rerunStale, rerun_failed: rerunFailed,
                            backend: backendOrDefault()})
    });
    let data = {};
    try { data = await res.json(); } catch (e) {}
    if (!res.ok) {
      errBox.textContent = "実行を開始できませんでした（HTTP " + res.status + "）: " +
        (data.error || "");
    } else {
      selected.clear();
    }
  } catch (e) {
    errBox.textContent = "実行を開始できませんでした（" + e + "）";
  }
  await tick();
}
function renderFetch(st) {
  let head;
  if (st.result === "running") head = "取得中（GitHub から issue を取得・更新チェック）";
  else if (st.result === "success") head = "取得完了（終了コード " + st.exit_code + "）";
  else head = "取得失敗（終了コード " + st.exit_code + "）— " + (st.message || "");
  document.getElementById("run-headline").textContent = targetPrefix(st) + head;
  const detail = document.getElementById("run-detail");
  detail.innerHTML = "";
  const r = st.fetch_result;
  const parts = [];
  if (r) {
    parts.push("対象 " + r.targets + " 件 / 新規取得 " + (r.fetched || []).length +
               " 件 / 取得済みのためスキップ " + r.skipped + " 件 / エラー " +
               (r.errors || []).length + " 件");
  }
  parts.push("経過 " + fmtElapsed(st.elapsed_sec));
  parts.push("開始 " + fmtTime(st.started_at));
  if (st.finished_at) parts.push("終了 " + fmtTime(st.finished_at));
  addLine(detail, parts.join(" / "));
  if (r && (r.errors || []).length) {
    for (const e of r.errors)
      addLine(detail, "エラー #" + e.issue + ": " + e.error, "warn");
  }
  if (r && r.update_check) {
    const uc = r.update_check;
    if (uc.ok)
      addLine(detail, "更新チェック: 完了済み " + uc.checked_done + " 件を確認、更新あり " +
              (uc.stale || []).length + " 件" +
              ((uc.stale || []).length ? "（" + uc.stale.map(function (n) { return "#" + n; })
                .join(", ") + "）" : ""));
    else if (uc.warning) addLine(detail, "警告：" + uc.warning, "warn");
  }
}
// 進捗表示の先頭に対象名を出す（#49）
function targetPrefix(st) {
  const parts = [];
  if (st.target) parts.push("対象 " + st.target);
  // 要約実行のときは AI サービスも出す（取得はサービスに依存しない）
  if (st.kind === "run" && st.backend_label) parts.push(st.backend_label);
  return parts.length ? "［" + parts.join(" / ") + "］" : "";
}
function renderRun(st) {
  const panel = document.getElementById("run-panel");
  document.getElementById("mock-banner").hidden = !st.harness_override;
  // ページを開いた時点で実行中なら、その対象の一覧に合わせる（切り替えは実行中ロック）
  if (!followedRun) {
    followedRun = true;
    if (st.running && st.target && st.target !== currentTarget &&
        targetNames().indexOf(st.target) >= 0) {
      currentTarget = st.target;
      rememberTarget();
      selected.clear();
    }
    // 実行中の AI サービスにも合わせる（実行中は切り替え不可）
    if (st.running && st.kind === "run" && BACKEND_LABELS[st.backend] &&
        st.backend !== backendOrDefault()) {
      currentBackend = st.backend;
      rememberBackend();
    }
  }
  runActive = !!st.running;
  renderTargetSelect();
  if (st.result === "idle") { panel.hidden = true; return; }
  panel.hidden = false;
  panel.className = st.result === "running" ? "" : st.result;
  document.getElementById("run-log-name").textContent = st.log_file || "";
  document.getElementById("run-log").textContent = st.log_tail || "";
  if (st.result === "error") document.getElementById("run-log-box").open = true;
  if (st.kind === "fetch") { renderFetch(st); return; }
  const items = (st.items || []).map(function (n) { return "#" + n; }).join(", ");
  let head;
  if (st.result === "running") head = "実行中：" + items;
  else if (st.result === "success")
    head = "完了：" + items + "（終了コード " + st.exit_code + "）";
  else head = "異常終了：" + items + "（終了コード " + st.exit_code + "）— " + st.message;
  document.getElementById("run-headline").textContent = targetPrefix(st) + head;
  const parts = [];
  if (st.current_item != null) {
    let cur = (st.running ? "現在の対象 #" : "最後の対象 #") + st.current_item;
    cur += "（完了した役割: " +
      ((st.roles_done_labels || []).join("・") || "なし") + "）";
    parts.push(cur);
  } else if (st.running) {
    parts.push("準備中（取得・事前確認）");
  }
  if (st.session_cost != null)
    parts.push("今回の消費 " + fmtCost(st.session_cost, st.backend) +
               "（" + (st.backend_label || "") + "）");
  else
    parts.push("今回の消費 " + Number(st.session_credits || 0).toFixed(2) + " credits");
  if (st.estimate_credits != null)
    parts.push("概算 約 " + (st.backend === "claude"
      ? fmtCost(st.estimate_credits, "claude", 2) : fmtCost(st.estimate_credits, "copilot", 1)));
  parts.push("経過 " + fmtElapsed(st.elapsed_sec));
  parts.push("開始 " + new Date(st.started_at).toLocaleString());
  if (st.finished_at) parts.push("終了 " + new Date(st.finished_at).toLocaleString());
  if (st.reset_failed) parts.push("--reset-failed 付き");
  if ((st.force_items || []).length)
    parts.push("再取得して最初から再実行: " +
               st.force_items.map(function (n) { return "#" + n; }).join(", "));
  if (!st.running && st.result === "success") parts.push(st.message);
  document.getElementById("run-detail").textContent = parts.join(" / ");
}
async function refreshStatus() {
  const res = await fetch("/api/run/status");
  const st = await res.json();
  renderRun(st);
  return st;
}
async function tick() {
  if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
  let st = null;
  try {
    st = await refreshStatus();
    await load();
  } catch (e) {
    document.getElementById("run-error").textContent = "状態の取得に失敗しました（" + e + "）";
  }
  // 実行中は 3 秒間隔でポーリングする（取得失敗時も続ける）
  if (st === null || st.running) pollTimer = setTimeout(tick, 3000);
}
document.getElementById("filters").addEventListener("click", function (e) {
  const f = e.target.dataset && e.target.dataset.filter;
  if (!f) return;
  currentFilter = f;
  for (const b of document.querySelectorAll("#filters button[data-filter]"))
    b.classList.toggle("active", b.dataset.filter === f);
  render();
});
document.getElementById("reload").addEventListener("click", tick);
document.getElementById("target-select").addEventListener("change", function (e) {
  switchTarget(e.target.value);
});
document.getElementById("backend-select").addEventListener("change", function (e) {
  switchBackend(e.target.value);
});
(async function init() {
  try {
    await loadTargets();
  } catch (e) {
    document.getElementById("warnings").textContent = "対象一覧の取得に失敗しました（" + e + "）";
  }
  tick();
})();
</script>
</body>
</html>
"""


# 成果物の別タブ表示ページ（GET /artifact?num=<番号>&name=<ファイル名>）。
# 本文はサーバ側で HTML エスケープして <pre> に埋め込む。スクリプト・スタイルは
# 応答ごとの nonce 付きのものだけを CSP で許可し、外部リソースは読まない。
# <pre> 直後の改行は HTML の仕様で読み飛ばされるため、本文先頭の改行を
# 失わないよう、テンプレート側で1つ改行を入れてある。
ARTIFACT_PAGE_HTML = """<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style nonce="__NONCE__">
body { font-family: sans-serif; margin: 1.2em; color: #222; }
h1 { font-size: 1.2em; margin: 0 0 0.6em; }
.toolbar { position: sticky; top: 0; background: #fff; padding: 0.4em 0;
           border-bottom: 1px solid #ddd; }
.toolbar button { margin-right: 0.4em; padding: 0.3em 1em; cursor: pointer; }
#copy-status { margin-left: 0.4em; font-size: 0.9em; }
#copy-status.ok { color: #2e7d32; font-weight: bold; }
#copy-status.ng { color: #c62828; }
#body { margin: 0.8em 0 0; padding: 0.8em; border: 1px solid #bbb;
        white-space: pre-wrap; word-break: break-word;
        font-family: monospace; font-size: 0.9em; }
.error { color: #c62828; }
.view-switch { margin-right: 1em; }
.view-switch button[aria-pressed="true"] { font-weight: bold; background: #dfe9f7;
                                           border-color: #5b84c4; }
#view-note { margin-left: 0.4em; font-size: 0.9em; color: #666; }
[hidden] { display: none !important; }
#preview { margin: 0.8em 0 0; padding: 0.4em 1.2em 1em; border: 1px solid #bbb;
           line-height: 1.6; word-break: break-word; }
#preview h1, #preview h2, #preview h3, #preview h4 { margin: 1.1em 0 0.5em;
           line-height: 1.3; }
#preview h1 { font-size: 1.5em; border-bottom: 1px solid #ddd; padding-bottom: 0.2em; }
#preview h2 { font-size: 1.3em; border-bottom: 1px solid #eee; padding-bottom: 0.15em; }
#preview h3 { font-size: 1.12em; }
#preview h4, #preview h5, #preview h6 { font-size: 1em; }
#preview ul, #preview ol { padding-left: 1.8em; }
#preview li { margin: 0.15em 0; }
#preview table { border-collapse: collapse; margin: 0.8em 0; display: block;
                 overflow-x: auto; }
#preview th, #preview td { border: 1px solid #bbb; padding: 0.3em 0.7em;
                           vertical-align: top; }
#preview th { background: #f0f0f0; }
#preview code { font-family: monospace; font-size: 0.92em; background: #f3f3f3;
                padding: 0.05em 0.3em; border-radius: 0.2em; }
#preview pre { background: #f6f6f6; border: 1px solid #ddd; padding: 0.7em;
               overflow-x: auto; }
#preview pre code { background: none; padding: 0; }
#preview blockquote { margin: 0.6em 0; padding: 0.1em 1em; color: #555;
                      border-left: 4px solid #ccc; }
#preview img { max-width: 100%; }
#preview hr { border: 0; border-top: 1px solid #ccc; }
#preview .diagram { margin: 0.8em 0; overflow-x: auto; }
#preview .diagram-note { font-size: 0.85em; color: #b26a00; margin: 0.2em 0 0.8em; }
</style>
</head>
<body>
<h1>__HEADING__</h1>
__CONTENT__
</body>
</html>
"""

# md ファイルのときだけ入れる部品（切替 UI と同梱ライブラリの読み込み）
ARTIFACT_VIEW_SWITCH = """<span class="view-switch" role="group" aria-label="表示切替">
<button id="view-text" type="button" aria-pressed="true">テキスト</button>
<button id="view-preview" type="button" aria-pressed="false">プレビュー</button>
<span id="view-note"></span>
</span>
"""
ARTIFACT_VENDOR_SCRIPTS = """<script nonce="__NONCE__" src="/vendor/marked.min.js"></script>
<script nonce="__NONCE__" src="/vendor/dompurify.min.js"></script>
"""

ARTIFACT_PAGE_CONTENT = """<div class="toolbar">
__VIEW_SWITCH__<button id="copy-btn" type="button">本文をコピー</button>
<button id="select-btn" type="button">本文を全選択</button>
<span id="copy-status" role="status" aria-live="polite"></span>
</div>
<pre id="body">
__BODY__</pre>
<div id="preview" hidden></div>
__VENDOR_SCRIPTS__<script nonce="__NONCE__">
"use strict";
(function () {
  const PAGE = __PAGE_CONFIG__;
  const pre = document.getElementById("body");
  const preview = document.getElementById("preview");
  const status = document.getElementById("copy-status");
  let timer = null;
  function show(msg, cls) {
    status.textContent = msg;
    status.className = cls;
    if (timer) clearTimeout(timer);
    if (cls === "ok") timer = setTimeout(function () {
      status.textContent = ""; status.className = "";
    }, 4000);
  }
  function selectBody() {
    const range = document.createRange();
    range.selectNodeContents(pre);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
  }
  // ---- テキスト／プレビュー切替（md のみ。切替 UI が無いページでは何もしない）
  const btnText = document.getElementById("view-text");
  const btnPreview = document.getElementById("view-preview");
  const viewNote = document.getElementById("view-note");
  const VIEW_KEY = "webui.artifactView";
  let rendered = false;
  // DOMPurify の設定：HTML プロファイルのみ（SVG・MathML は不可）。
  // script・イベント属性・javascript: URL は DOMPurify が既定で除去する。
  // 加えて、見た目や送信に関わる要素・属性も落とす。
  const PURIFY_CONFIG = {
    USE_PROFILES: {html: true},
    FORBID_TAGS: ["style", "form", "button", "textarea", "select", "option",
                  "iframe", "object", "embed", "link", "meta", "base"],
    FORBID_ATTR: ["style", "srcset", "formaction"]
  };
  function libsReady() {
    return !!(window.marked && typeof window.marked.parse === "function" &&
              window.DOMPurify && typeof window.DOMPurify.sanitize === "function" &&
              window.DOMPurify.isSupported);
  }
  function addNote(after, msg) {
    const p = document.createElement("p");
    p.className = "diagram-note";
    p.textContent = msg;
    after.after(p);
  }
  function toDataUrl(blob) {
    return new Promise(function (resolve, reject) {
      const r = new FileReader();
      r.onload = function () { resolve(r.result); };
      r.onerror = function () { reject(r.error); };
      r.readAsDataURL(blob);
    });
  }
  // ```plantuml ブロックを順に SVG 化する。失敗・未設定時はコードブロックのまま
  async function renderDiagrams() {
    const codes = Array.from(preview.querySelectorAll("pre > code.language-plantuml"));
    let available = PAGE.plantuml;
    for (const code of codes) {
      const block = code.parentElement;
      if (!available) {
        addNote(block, "PlantUML が未設定のため、図のテキストのまま表示しています");
        continue;
      }
      try {
        const res = await fetch("/api/plantuml", {
          method: "POST",
          headers: {"Content-Type": "application/json", "X-WebUI-Token": PAGE.token},
          body: JSON.stringify({source: code.textContent})
        });
        if (res.status === 404 || res.status === 501) {
          available = false;
          addNote(block, "PlantUML が使えないため、図のテキストのまま表示しています");
          continue;
        }
        if (!res.ok) {
          let msg = "";
          try { msg = (await res.json()).error || ""; } catch (e) {}
          addNote(block, "図に変換できませんでした（HTTP " + res.status + "）" +
                  (msg ? "：" + msg : ""));
          continue;
        }
        const svg = await res.blob();
        // img の data URI で表示する（SVG 内のスクリプトは実行されない）
        const url = await toDataUrl(new Blob([svg], {type: "image/svg+xml"}));
        const fig = document.createElement("div");
        fig.className = "diagram";
        const img = document.createElement("img");
        img.alt = "PlantUML 図";
        img.src = url;
        fig.appendChild(img);
        const src = document.createElement("details");
        const sum = document.createElement("summary");
        sum.textContent = "図のテキスト";
        src.appendChild(sum);
        block.replaceWith(fig);
        src.appendChild(block);
        fig.appendChild(src);
      } catch (e) {
        addNote(block, "図に変換できませんでした（" + e + "）");
      }
    }
  }
  function renderPreview() {
    const html = window.marked.parse(pre.textContent, {gfm: true, async: false});
    preview.innerHTML = window.DOMPurify.sanitize(html, PURIFY_CONFIG);
    renderDiagrams();
  }
  function setView(view, remember) {
    if (!btnText || !btnPreview) return;
    const toPreview = view === "preview";
    if (toPreview && !rendered) {
      if (!libsReady()) {
        viewNote.textContent = "プレビュー用ライブラリを読み込めなかったため、テキストで表示しています";
        btnPreview.disabled = true;
        return;
      }
      try {
        renderPreview();
        rendered = true;
      } catch (e) {
        viewNote.textContent = "プレビューを表示できませんでした（" + e + "）";
        return;
      }
    }
    pre.hidden = toPreview;
    preview.hidden = !toPreview;
    btnText.setAttribute("aria-pressed", String(!toPreview));
    btnPreview.setAttribute("aria-pressed", String(toPreview));
    if (remember) {
      try { localStorage.setItem(VIEW_KEY, view); } catch (e) {}
    }
  }
  if (btnText && btnPreview) {
    if (libsReady()) {
      window.DOMPurify.addHook("afterSanitizeAttributes", function (node) {
        // リンクは別タブで開き、遷移元を渡さない
        if (node.tagName === "A" && node.hasAttribute("href")) {
          node.setAttribute("target", "_blank");
          node.setAttribute("rel", "noopener noreferrer");
        }
      });
    }
    btnText.addEventListener("click", function () { setView("text", true); });
    btnPreview.addEventListener("click", function () { setView("preview", true); });
    let saved = null;
    try { saved = localStorage.getItem(VIEW_KEY); } catch (e) {}
    // 既定はプレビュー（前回テキストを選んでいればテキスト）
    setView(saved === "text" ? "text" : "preview", false);
  }
  // 選択・execCommand によるコピーは表示中の生テキストに対して行う
  function showText() {
    if (pre.hidden) setView("text", false);
  }
  // クリップボード API が使えない環境向け：選択してから execCommand で試す
  function fallbackCopy() {
    showText();
    selectBody();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    if (ok) show("コピーしました（" + pre.textContent.length + " 文字）", "ok");
    else show("自動コピーできませんでした。本文を選択したので Ctrl+C（Mac は ⌘+C）でコピーしてください", "ng");
  }
  document.getElementById("copy-btn").addEventListener("click", function () {
    const text = pre.textContent;
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(function () {
        show("コピーしました（" + text.length + " 文字）", "ok");
      }, fallbackCopy);
    } else {
      fallbackCopy();
    }
  });
  document.getElementById("select-btn").addEventListener("click", function () {
    showText();
    selectBody();
    show("本文を選択しました。Ctrl+C（Mac は ⌘+C）でコピーできます", "");
  });
})();
</script>"""


def render_artifact_page(number: int | None, name: str | None,
                         text: str | None, error: str | None,
                         plantuml_enabled: bool = False,
                         target_name: str | None = None) -> tuple[str, str]:
    """別タブ表示ページの HTML と、その CSP 用 nonce を返す。

    .md のときだけ、テキスト／プレビュー切替と同梱ライブラリの読み込みを
    入れる（review.json 等はテキスト表示のみ）。
    """
    nonce = secrets.token_urlsafe(16)
    if number is not None and name is not None:
        label = f"#{number} {name}"
    else:
        label = "成果物"
    if target_name:
        label += f"（{target_name}）"
    if error is None:
        is_md = bool(name and name.endswith(".md"))
        page_config = {"markdown": is_md,
                       "plantuml": bool(is_md and plantuml_enabled),
                       "token": RUN_TOKEN if is_md else ""}
        # JSON を <script> に埋め込むので、</script> 等で抜けられないよう < > & を逃がす
        page_json = (json.dumps(page_config, ensure_ascii=True)
                     .replace("<", "\\u003c").replace(">", "\\u003e")
                     .replace("&", "\\u0026"))
        content = (ARTIFACT_PAGE_CONTENT
                   .replace("__VIEW_SWITCH__", ARTIFACT_VIEW_SWITCH if is_md else "")
                   .replace("__VENDOR_SCRIPTS__",
                            ARTIFACT_VENDOR_SCRIPTS if is_md else "")
                   .replace("__NONCE__", nonce)
                   .replace("__PAGE_CONFIG__", page_json)
                   .replace("__BODY__", html.escape(text or "", quote=False)))
    else:
        content = f'<p class="error">{html.escape(error)}</p>'
    page = (ARTIFACT_PAGE_HTML
            .replace("__NONCE__", nonce)
            .replace("__TITLE__", html.escape(label))
            .replace("__HEADING__", html.escape(label))
            .replace("__CONTENT__", content))
    return page, nonce


class Handler(BaseHTTPRequestHandler):
    server_version = "WebUI/1"

    def log_message(self, format, *args):  # noqa: A002 - 標準の署名に合わせる
        sys.stderr.write("%s - %s\n" % (self.address_string(),
                                        format % args))

    def _host_allowed(self) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        if host.startswith("["):
            hostname = host[1:].split("]", 1)[0]
        else:
            hostname = host.split(":", 1)[0]
        return hostname in ALLOWED_HOSTS

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, code: int, obj: dict) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send(code, body, "application/json; charset=utf-8")

    def do_GET(self) -> None:
        if not self._host_allowed():
            self._send_json(403, {"error": "Host ヘッダが許可されていません"})
            return
        parsed = urlparse(self.path)
        if parsed.path == "/":
            html = INDEX_HTML.replace("__WEBUI_RUN_TOKEN__", RUN_TOKEN)
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            # トークン入りのページを古いまま使い回させない
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/api/run/status":
            self._send_json(200, RUNS.status())
            return
        if parsed.path == "/api/targets":
            try:
                all_targets = T.list_targets(H.load_config())
            except T.TargetError as e:
                self._send_json(500, {"error": f"config.json の対象設定が不正です: {e}"})
                return
            except Exception as e:
                self._send_json(500, {"error": f"対象一覧の取得に失敗しました: {e}"})
                return
            self._send_json(200, {
                "targets": [T.public_info(t) for t in all_targets],
                "default": all_targets[0]["name"]})
            return
        if parsed.path == "/api/issues":
            params = parse_qs(parsed.query, keep_blank_values=True)
            status_filter = (params.get("status") or [None])[0]
            if status_filter is not None and status_filter not in STATUS_LABELS:
                self._send_json(400, {
                    "error": "status は done / failed / pending / running のいずれかです"})
                return
            try:
                _target, cfg, all_targets = resolve_request_target(params)
            except TargetRequestError as e:
                self._send_target_error(e)
                return
            # 表示する AI サービス（#51）。未指定は config の backend、不正は 400
            backends = params.get("backend")
            try:
                if backends is None:
                    backend = B.resolve_backend(cfg)
                elif len(backends) != 1:
                    raise B.BackendError("backend は1つだけ指定してください")
                else:
                    backend = B.validate_backend(backends[0])
            except B.BackendError as e:
                self._send_json(400, {"error": str(e), "code": "backend"})
                return
            try:
                payload = collect_payload(cfg, backend)
                payload["targets"] = [T.public_info(t) for t in all_targets]
                RUNS.overlay(payload)
            except B.BackendConfigError as e:
                self._send_json(500, {"error": f"AI サービスの設定が不正です: {e}"})
                return
            except Exception as e:
                self._send_json(500, {"error": f"一覧の取得に失敗しました: {e}"})
                return
            if status_filter is not None:
                payload["issues"] = [i for i in payload["issues"]
                                     if i["status"] == status_filter]
            self._send_json(200, payload)
            return
        m = ARTIFACT_PATH_RE.fullmatch(parsed.path)
        if m:
            self._get_artifact(int(m.group(1)), parsed.query)
            return
        if parsed.path == "/artifact":
            self._get_artifact_page(parsed.query)
            return
        if parsed.path.startswith("/vendor/"):
            self._get_vendor(parsed.path)
            return
        self._send_json(404, {"error": "not found"})

    def _send_target_error(self, e: TargetRequestError) -> None:
        # 画面側が「設定から消えた対象」を見分けられるよう code を付ける
        self._send_json(e.code, {"error": e.message,
                                 "code": "target" if e.code == 400 else "config"})

    def _get_vendor(self, url_path: str) -> None:
        """同梱ライブラリ（許可リストの2ファイルのみ）を配信する。"""
        data = read_vendor(url_path)
        if data is None:
            self._send_json(404, {"error": "not found"})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/javascript; charset=utf-8")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", VENDOR_CACHE_CONTROL)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_artifact_page(self, code: int, number: int | None,
                            name: str | None, text: str | None = None,
                            error: str | None = None,
                            target_name: str | None = None) -> None:
        plantuml_enabled = False
        if error is None:
            try:
                plantuml_enabled = plantuml_settings(H.load_config()) is not None
            except Exception:
                plantuml_enabled = False
        page, nonce = render_artifact_page(number, name, text, error,
                                           plantuml_enabled, target_name)
        body = page.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("X-Content-Type-Options", "nosniff")
        # nonce 付きのスクリプト・スタイル以外は実行・適用させない。同梱
        # ライブラリ（/vendor/*.js）も nonce 付きの <script src> で読む。
        # 通信は同一オリジン（PlantUML API）のみ、画像は data URI（PlantUML の
        # SVG）のみ許可し、外部リソースは一切読まない。
        self.send_header("Content-Security-Policy",
                         f"default-src 'none'; script-src 'nonce-{nonce}'; "
                         f"style-src 'nonce-{nonce}'; img-src data:; "
                         "connect-src 'self'; base-uri 'none'; "
                         "form-action 'none'; frame-ancestors 'none'")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _get_artifact_page(self, query: str) -> None:
        """成果物の別タブ表示ページ。判定・ステータスは artifact API に揃える。

        番号が不正（ASCII 数字 1〜9 桁でない・無い・複数）は、API で
        パスが一致しない場合と同じく 404。name の個数違い・許可リスト外は
        400、成果物が無ければ 404（read_artifact をそのまま使う）。
        """
        params = parse_qs(query, keep_blank_values=True)
        nums = params.get("num") or []
        if len(nums) != 1 or not ARTIFACT_NUM_RE.fullmatch(nums[0]):
            self._send_artifact_page(404, None, None, error="issue 番号が不正です")
            return
        number = int(nums[0])
        names = params.get("name") or []
        if len(names) != 1:
            self._send_artifact_page(400, number, None,
                                     error="name を1つ指定してください")
            return
        name = names[0]
        # 見出しに出す名前は許可リスト内のものだけ（入力文字列をそのまま出さない）
        shown = name if name in ARTIFACT_NAMES else None
        try:
            target, cfg, _all = resolve_request_target(params)
        except TargetRequestError as e:
            self._send_artifact_page(e.code, number, shown, error=e.message)
            return
        tname = target["name"]
        try:
            text = read_artifact(cfg, number, name)
        except ArtifactError as e:
            self._send_artifact_page(e.code, number, shown, error=e.message,
                                     target_name=tname)
            return
        except Exception as e:
            self._send_artifact_page(500, number, shown,
                                     error=f"成果物の取得に失敗しました: {e}",
                                     target_name=tname)
            return
        self._send_artifact_page(200, number, shown, text=text, target_name=tname)

    def _get_artifact(self, number: int, query: str) -> None:
        params = parse_qs(query, keep_blank_values=True)
        names = params.get("name") or []
        if len(names) != 1:
            self._send_json(400, {"error": "name を1つ指定してください"})
            return
        try:
            _target, cfg, _all = resolve_request_target(params)
        except TargetRequestError as e:
            self._send_target_error(e)
            return
        try:
            text = read_artifact(cfg, number, names[0])
        except ArtifactError as e:
            self._send_json(e.code, {"error": e.message})
            return
        except Exception as e:
            self._send_json(500, {"error": f"成果物の取得に失敗しました: {e}"})
            return
        body = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        # ブラウザに HTML 等として解釈させない
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        if not self._host_allowed():
            self._send_json(403, {"error": "Host ヘッダが許可されていません"})
            return
        parsed = urlparse(self.path)
        path = parsed.path
        if path not in ("/api/run", "/api/fetch", "/api/plantuml"):
            self._send_json(404, {"error": "not found"})
            return
        token = self.headers.get("X-WebUI-Token") or ""
        if not hmac.compare_digest(token.encode("utf-8", "replace"),
                                   RUN_TOKEN.encode("utf-8")):
            self._send_json(403, {"error": "トークンがありません、または一致しません。"
                                           "画面を再読み込みしてください"})
            return
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = -1
        if length < 0:
            self._send_json(400, {"error": "Content-Length が不正です"})
            return
        max_bytes = PLANTUML_BODY_MAX_BYTES if path == "/api/plantuml" else RUN_BODY_MAX_BYTES
        if length > max_bytes:
            self._send_json(413, {"error": "本文が大きすぎます"})
            return
        body = self.rfile.read(length) if length else b""
        if path == "/api/plantuml":
            self._post_plantuml(body)
            return
        try:
            _target, cfg, _all = resolve_request_target(
                parse_qs(parsed.query, keep_blank_values=True))
        except TargetRequestError as e:
            self._send_target_error(e)
            return
        try:
            if path == "/api/fetch":
                # 本文は使わない（空、または {} を想定）
                result = RUNS.start_fetch(cfg)
            else:
                result = RUNS.start(cfg, body)
        except RunError as e:
            self._send_json(e.code, {"error": e.message})
            return
        except Exception as e:
            self._send_json(500, {"error": f"実行の開始に失敗しました: {e}"})
            return
        self._send_json(202, result)

    def _post_plantuml(self, body: bytes) -> None:
        """図テキストを SVG にして返す（plantuml_jar 未設定・不在時は 501）。"""
        try:
            cfg = H.load_config()
            if plantuml_settings(cfg) is None:
                raise PlantUMLError(501, "PlantUML は未設定です（config.json の plantuml_jar）")
            svg = render_plantuml(cfg, parse_plantuml_request(body))
        except PlantUMLError as e:
            self._send_json(e.code, {"error": e.message})
            return
        except Exception as e:
            self._send_json(500, {"error": f"PlantUML の変換に失敗しました: {e}"})
            return
        self.send_response(200)
        self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
        self.send_header("X-Content-Type-Options", "nosniff")
        # 直接開かれても SVG 内のスクリプトを実行させない
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; style-src 'unsafe-inline'; sandbox")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(svg)))
        self.end_headers()
        self.wfile.write(svg)

    def _method_not_allowed(self) -> None:
        if not self._host_allowed():
            self._send_json(403, {"error": "Host ヘッダが許可されていません"})
            return
        self._send_json(405, {"error": "このメソッドは使えません"})

    do_PUT = _method_not_allowed
    do_DELETE = _method_not_allowed
    do_PATCH = _method_not_allowed


def resolve_port(cfg: dict, cli_port: int | None) -> int:
    if cli_port is not None:
        return cli_port
    configured = cfg.get("webui_port")
    if isinstance(configured, int) and 1 <= configured <= 65535:
        return configured
    return DEFAULT_PORT


def resolve_harness_script() -> tuple[str, bool]:
    """起動するスクリプトを決める（差し替え口。モック検証用）。

    環境変数 WEBUI_HARNESS_SCRIPT が空でなければ、そのパスの Python
    スクリプトを harness.py の代わりに使う。存在しなければ ValueError。
    """
    override = os.environ.get(HARNESS_OVERRIDE_ENV, "").strip()
    if not override:
        return HARNESS_SCRIPT, False
    path = os.path.abspath(os.path.expanduser(override))
    if not os.path.isfile(path):
        raise ValueError(f"{HARNESS_OVERRIDE_ENV} のファイルがありません: {path}")
    return path, True


def main(argv: list[str] | None = None) -> int:
    global RUNS
    parser = argparse.ArgumentParser(
        description="issue 要約状況 Web UI（一覧・成果物閲覧・要約実行）")
    parser.add_argument("--port", type=int, default=None,
                        help="ポート番号（config.json の webui_port を上書き）")
    args = parser.parse_args(argv)
    if args.port is not None and not (1 <= args.port <= 65535):
        parser.error("--port は 1〜65535 で指定してください")
    try:
        script, overridden = resolve_harness_script()
    except ValueError as e:
        print(e)
        return 1
    RUNS = RunManager(script, overridden)
    if overridden:
        print(f"注意：{HARNESS_OVERRIDE_ENV} が指定されています。実行指示では "
              f"harness.py の代わりに {script} を起動します（検証用）。", flush=True)
    cfg = H.load_config()
    try:
        all_targets = T.list_targets(cfg)
    except T.TargetError as e:
        print(f"config.json の対象設定が不正です: {e}")
        return 1
    try:
        B.check_config(cfg)
    except B.BackendConfigError as e:
        print(f"AI サービスの設定が不正です: {e}")
        return 1
    print("対象: " + ", ".join(t["name"] for t in all_targets)
          + f"（{len(all_targets)} 件。既定は先頭）", flush=True)
    port = resolve_port(cfg, args.port)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as e:
        print(f"ポート {port} で起動できませんでした（{e}）。")
        print("別のポートを使う場合は --port <番号> で指定するか、"
              "harness/config.json の webui_port を変更してください。")
        return 1
    print(f"Web UI: http://127.0.0.1:{port}/  （Ctrl+C で終了）", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n終了します。")
        status = RUNS.status()
        if status.get("running"):
            print(f"注意：実行中のハーネス（pid {status.get('pid')}）があります。"
                  "結果は state.json に記録されます。")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
