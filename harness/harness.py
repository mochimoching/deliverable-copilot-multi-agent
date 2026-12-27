"""ハーネス — 進行役。

設計書（docs/harness-design.md）に基づく実装。
取得（fetcher.py）→ translator → planner → writer → reviewer → fixer を
件ごとに新規プロセスで直列に回し、決定的検証（validate.py）を通った
件だけを done にする一気通貫の基盤。
役割の基準は、同梱のガイドライン（config の guidelines_dir、既定は
ハーネス内の guidelines/ にある TRANSLATION / SUMMARY / REVIEW の
各ガイドライン）をプロンプトに全文埋め込んで渡す。AI明示と #参照の
リンク化はモデルに任せず、ハーネスの決定的後処理で適用する。
実行結果の保存先は、既定ではリポジトリルート（ハーネスフォルダの親）
基準の outputs/run/{fetch.owner}/{fetch.repo}/{fetch.milestone}/ で、
件ごとの成果物はその下の {issue番号}/ に入る。状態は保存先直下の
state.json（原子的更新）、呼び出し記録は run-log.jsonl（追記型）に
即時永続化し、中断・再起動からは state だけで再開できる。
config の fetch に owner/repo/milestone が欠けている場合は、従来の
harness/runs/ にフォールバックする。--runs-dir の明示指定は上書きと
して残し、指定時はハーネスフォルダ基準で解決する。

使い方:
    python3 harness.py                 # 残件をすべて実行（必要なら取得から）
    python3 harness.py --limit 2       # 先頭2件だけ（小規模確認用）
    python3 harness.py --items 5158,5514
    python3 harness.py --reset-failed  # failed の件を pending に戻して再実行
    python3 harness.py --status        # 進捗だけ表示
    python3 harness.py --fetch-only    # GitHub からの取得だけを行う
    python3 harness.py --fetch-only --fetch-numbers 5158,5570  # 番号指定で取得
    python3 harness.py --backfill-translate  # done 済みの件に翻訳だけ補完
    python3 harness.py --retranslate-titles  # タイトルが未訳の件だけ翻訳を再実行
    python3 harness.py --runs-dir runs-e2e   # 保存先を明示指定して実行（実験用）
    python3 harness.py --fetch-only --check-updates  # 取得＋完了済み件の更新チェック
    python3 harness.py --force-items 5158  # 完了済み・失敗の件を再取得して最初から再実行
    python3 harness.py --target spring-batch --status  # 対象を選んで実行（#49）
    python3 harness.py --backend claude --limit 1  # AI サービスを選んで実行（#51）

AI サービス（#51）：config の backend（"copilot" 既定／"claude"）または
--backend（config より優先）で、役割の呼び出し先を GitHub Copilot CLI
（copilot_runner）と Claude Code（claude_runner）で切り替える。予算ガード・
run-log の累計・概算の単位はサービスごとに分ける（copilot: credits、
claude: USD）。定義と累計の計算は backends.py に一本化している。

対象（#49）：config の targets に複数の対象（owner/repo/milestone/state）を
設定でき、--target <name> で選ぶ（省略時は先頭）。targets が無い／空なら
従来どおり fetch の owner/repo/milestone/state が唯一の対象。対象の解決は
targets.resolve_target に一本化し、以降の処理はすべて対象ごとの実効 config
（fetch と exclude_issues を対象の値に差し替えたもの）で動く。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import backends as B  # noqa: E402
import validate as V  # noqa: E402
import fetcher  # noqa: E402
import stale as S  # noqa: E402
import targets as T  # noqa: E402
from copilot_runner import run_copilot  # noqa: E402
from claude_runner import run_claude  # noqa: E402

REPO_ROOT = os.path.dirname(HERE)
RUNS_DIR = os.path.join(HERE, "runs")
STATE_PATH = os.path.join(RUNS_DIR, "state.json")
LOG_PATH = os.path.join(RUNS_DIR, "run-log.jsonl")
CONFIG_PATH = os.path.join(HERE, "config.json")

READ_ONLY_ALLOW = ("read",)
READ_ONLY_DENY = ("shell", "write")

# --force-items で削除して作り直す成果物フォルダ内のファイル（logs/ は残す）
RERUN_FILES = ("input_issue.md", "input_diff.txt", S.INPUT_META_NAME,
               "translated.md", "plan.md", "draft.md", "review.json",
               "final.md")
# Web UI が取得結果を読み取るための機械可読な結果行の接頭辞
FETCH_RESULT_PREFIX = "@@FETCH_RESULT "


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_config() -> dict:
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)


def load_target_config(name: str | None = None) -> tuple[dict, dict]:
    """config を読み、対象 name（None なら先頭）を (対象, 実効 config) で返す。

    設定不備・存在しない対象は targets.TargetError。
    """
    return T.resolve_target(load_config(), name)


def default_runs_dir(cfg: dict) -> str:
    """既定の保存先を解決する。

    config の fetch に owner/repo/milestone が揃っていれば、リポジトリ
    ルート（ハーネスフォルダの親）基準の
    outputs/run/{owner}/{repo}/{milestone}/ を返す。欠けている場合は
    従来の harness/runs/ にフォールバックする。
    """
    fetch = cfg.get("fetch") or {}
    parts = [fetch.get("owner"), fetch.get("repo"), fetch.get("milestone")]
    if all(isinstance(p, str) and p for p in parts):
        return os.path.join(REPO_ROOT, "outputs", "run", *parts)
    return os.path.join(HERE, "runs")


def _resolve_bin(configured: str, default_name: str) -> str:
    """実行ファイル名を実行可能なパスに解決する（backends.<サービス>.bin 共通）。

    既定値は default_name（PATH 経由）。PATH にない環境では、よくある導入先
    ~/.local/bin/<default_name> を探し、見つかればそれを使う。絶対パス指定の
    場合はそのまま使う。どれにも当てはまらなければ設定値を返し、呼び出し
    時のエラーに任せる。
    """
    configured = configured or default_name
    if os.sep in configured and os.path.isfile(configured):
        return configured
    found = shutil.which(configured)
    if found:
        return found
    fallback = os.path.expanduser(f"~/.local/bin/{default_name}")
    if os.path.isfile(fallback):
        return fallback
    return configured


def resolve_bin(cfg: dict, backend: str) -> str:
    """backend の実行ファイル（backends.<サービス>.bin。既定はサービス名）を解決する。"""
    return _resolve_bin(B.bin_for(cfg, backend), backend)


def run_settings(cfg: dict) -> dict:
    """この実行のサービス設定（main で解決済みの値。無ければ config から）。"""
    if "run_settings" in cfg:
        return cfg["run_settings"]
    return B.backend_settings(cfg, run_backend(cfg))


def run_backend(cfg: dict) -> str:
    """この実行の AI サービス（main で解決済みの値。未設定なら copilot）。"""
    b = cfg.get("backend")
    return b if b in B.BACKENDS else B.DEFAULT_BACKEND


def run_model(cfg: dict) -> str | None:
    """この実行のモデル名（main で解決済みの値。無ければ config から）。"""
    if "run_model" in cfg:
        return cfg["run_model"]
    return B.model_for(cfg, run_backend(cfg))


def display_model(cfg: dict) -> str | None:
    """AI明示・記録に書くモデル名。

    指定モデル（run_model）が無い（backends.claude.model が null で CLI 既定に任せる）
    場合は、事前確認の応答から分かった実際のモデル名（detected_model）。
    呼び出しには --model を付けないまま（CLI 既定に任せる）にする。
    """
    return run_model(cfg) or cfg.get("detected_model")


def cost_label(cfg: dict, value: float) -> str:
    return B.fmt_cost(value, run_backend(cfg))


def load_state(cfg: dict) -> dict:
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {
        "version": 1,
        # 従来どおり Copilot のモデル名（旧 config の model）を記録する
        "model": B.model_for(cfg, "copilot"),
        "created": now_iso(),
        "budget_warned": False,
        "items": {},
    }


def save_state(state: dict) -> None:
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, STATE_PATH)


def append_log(entry: dict) -> None:
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def log_total(backend: str) -> float:
    """run-log のうち backend の行の累計（単位は backend のもの）。

    backend の記録が無い既存行は copilot（credits）として数える。
    """
    return B.sum_log(LOG_PATH, backend)


def log_item_total(item: str, backend: str) -> float:
    return B.sum_log(LOG_PATH, backend, item=item)


def log_total_credits() -> float:
    """Copilot の累計 credits（#51 以前からの互換用）。"""
    return log_total("copilot")


def log_item_credits(item: str) -> float:
    return log_item_total(item, "copilot")


def discover_items(cfg: dict) -> list[int]:
    issues_dir = os.path.join(fetcher.effective_input_base(cfg), "issues")
    if not os.path.isdir(issues_dir):
        return []
    nums = []
    for name in os.listdir(issues_dir):
        if name.startswith("issue_") and name.endswith(".md"):
            nums.append(int(name[len("issue_"):-len(".md")]))
    exclude = set(cfg.get("exclude_issues", []))
    return sorted(n for n in nums if n not in exclude)


# ---------------------------------------------------------------- 完了判定（#47）
# state.json は git 管理外の作業用キャッシュなので、別環境で clone すると
# 成果物（final.md）はあるのに state.json が無い。その場合でも誤って再実行
# しないよう、final.md の存在を「完了」の証拠として扱う。優先順位:
#   1. state が done                   → 完了（根拠 state）
#   2. state が failed                 → 失敗（final.md があっても。再実行で
#      検証に落ちた・途中で止まった final.md は未検証のため）
#   3. state が途中段階（translated〜verified）→ 途中段階のまま（final.md が
#      あっても。後処理・決定的検証が済んでいない final.md のため。再開すれば
#      済んだ役割は呼ばずに検証だけ行う）
#   4. 記録なし・pending・不明な値     → final.md があれば完了（根拠 artifact）
#                                         無ければ未要約
FINAL_NAME = "final.md"
IN_PROGRESS_STATUSES = ("translated", "planned", "drafted", "reviewed",
                        "fixed", "verified")


def has_final(runs_dir: str, num) -> bool:
    """成果物フォルダに中身のある final.md があるか（空ファイルは証拠にしない）。"""
    path = os.path.join(runs_dir, str(num), FINAL_NAME)
    try:
        return os.path.isfile(path) and os.path.getsize(path) > 0
    except OSError:
        return False


def judge_status(rec, final_exists: bool) -> tuple[str, str | None]:
    """件の実効状態を (状態, 完了の根拠) で返す。

    状態は done／failed／pending（途中段階を含む）、完了の根拠は
    done のときだけ "state" または "artifact"（それ以外は None）。
    """
    raw = rec.get("status") if isinstance(rec, dict) else None
    if raw == "done":
        return "done", "state"
    if raw == "failed":
        return "failed", None
    if raw in IN_PROGRESS_STATUSES:
        return "pending", None
    if final_exists:
        return "done", "artifact"
    return "pending", None


def item_status(state: dict, num) -> tuple[str, str | None]:
    """state と成果物フォルダ（RUNS_DIR）から件の実効状態を返す。"""
    rec = (state.get("items") or {}).get(str(num))
    return judge_status(rec, has_final(RUNS_DIR, num))


def artifact_done_numbers(state_items: dict, runs_dir: str) -> list[int]:
    """成果物（final.md）から完了と判定される件の番号（state で done の件は含まない）。"""
    nums = []
    if not os.path.isdir(runs_dir):
        return nums
    for name in os.listdir(runs_dir):
        if not (name.isascii() and name.isdigit()):
            continue
        rec = (state_items or {}).get(name)
        if judge_status(rec, has_final(runs_dir, name)) == ("done", "artifact"):
            nums.append(int(name))
    return sorted(nums)


# ---------------------------------------------------------------- guidelines
_GUIDELINES: dict = {}


def load_guidelines(cfg: dict) -> dict:
    """ガイドライン（config の guidelines_dir）を読み込む。

    既定はハーネス同梱の guidelines/（相対指定はハーネスの置き場所を
    基準に解決する。絶対パス指定も可）。プロンプトに全文を埋め込んで渡す。
    """
    global _GUIDELINES
    if _GUIDELINES:
        return _GUIDELINES
    base = os.path.expanduser(cfg.get("guidelines_dir") or "")
    if base and not os.path.isabs(base):
        base = os.path.join(HERE, base)
    files = cfg.get("guideline_files") or {
        "translation": "TRANSLATION_GUIDELINE.md",
        "summary": "SUMMARY_GUIDELINE.md",
        "review": "REVIEW_GUIDELINE.md",
    }
    out = {}
    for key, name in files.items():
        path = os.path.join(base, name)
        with open(path, encoding="utf-8") as f:
            out[key] = f.read()
    _GUIDELINES = out
    return out


# ガイドライン内の記述とハーネスの実行契約が衝突する場合の優先順位の明示。
# Claude 側パイプラインでも、AI明示やリンク化はモデルに任せず後処理で
# 決定的に適用している。ここでも同じ分担にする。
_PRECEDENCE = (
    "【優先順位の明示】ガイドライン本文中にある出力ディレクトリ・ファイル名・"
    "パラメータ（temperature / max_tokens 等）に関する記述は、この実行では"
    "適用しません。以下の「実行契約」（読み書きするファイル名、AI明示と"
    "#参照リンク化の扱い、出力形式）が優先します。\n"
)


def _embed(title: str, guideline: str) -> str:
    return (f"===== ガイドライン開始（{title}） =====\n"
            f"{guideline}\n"
            f"===== ガイドライン終了（{title}） =====\n")


# ---------------------------------------------------------------- key files (#55)
# writer / fixer に提示する変更対象の主要ファイルの上限件数
KEY_FILES_MAX = 10
# 一覧で優先するソースコードの拡張子（クラス名として本文に出しやすいもの）
_CODE_EXTS = (".java", ".kt", ".groovy", ".scala")


def key_files(diff_text: str | None) -> list[str] | None:
    """検証5と同じ基準（validate.source_files）の主要ファイル名一覧。

    diff が無い題材は None。重複を除き、ソースコード（_CODE_EXTS）を先に、
    それ以外（pom.xml・ドキュメント等）を後に並べる（各群内は diff の出現順）。
    """
    if diff_text is None:
        return None
    seen: list[str] = []
    for name in V.source_files(diff_text):
        if name not in seen:
            seen.append(name)
    code = [n for n in seen if n.lower().endswith(_CODE_EXTS)]
    other = [n for n in seen if not n.lower().endswith(_CODE_EXTS)]
    return code + other


def key_files_block(files: list[str] | None, limit: int = KEY_FILES_MAX) -> str:
    """プロンプトに埋め込む一覧（先頭 limit 件＋「ほかN件」）。空なら ""。"""
    if not files:
        return ""
    lines = []
    for name in files[:limit]:
        stem = os.path.splitext(name)[0]
        if stem != name and name.lower().endswith(_CODE_EXTS):
            lines.append(f"  - `{name}`（クラス名 `{stem}`）")
        else:
            lines.append(f"  - `{name}`")
    if len(files) > limit:
        lines.append(f"  - ほか{len(files) - limit}件（省略）")
    return "\n".join(lines) + "\n"


def _writer_key_files_note(files: list[str] | None) -> str:
    block = key_files_block(files)
    if not block:
        return ""
    return (
        "- 【必須】この修正の変更対象の主要ファイル（diff から抽出。"
        "テストファイルは除外）は次のとおりです:\n"
        + block +
        "  変更対象の主要ファイル名（クラス名）を本文（課題概要／原因／"
        "対応方針のいずれか）に必ず含めること。ファイル名の列挙だけで"
        "済ませず、変更内容の説明の中で自然に触れること（例：「`FooReader` "
        "に状態を保持する処理を追加した」）。少なくとも中心となる変更対象の"
        "名前は必ず出すこと。名前はバッククォートで囲むこと。この言及が"
        "無い要約は検証で不合格になります。\n")


def _fixer_key_files_note(files: list[str] | None) -> str:
    block = key_files_block(files)
    if not block:
        return ""
    return (
        "【必須】この修正の変更対象の主要ファイル（diff から抽出。テスト"
        "ファイルは除外）は次のとおりです:\n"
        + block +
        "修正の際、本文中のこれらのファイル名（クラス名）への言及を消さない"
        "でください。draft.md の本文（課題概要／原因／対応方針）にどれも"
        "現れていない場合は、変更内容の説明の中で自然に触れる形で、中心と"
        "なる変更対象の名前をバッククォートで囲んで追加してください"
        "（これは issues に無くても行うこと）。この言及が無い要約は検証で"
        "不合格になります。\n")


# ---------------------------------------------------------------- prompts
def translator_prompt(guideline: str, retry_note: str = "") -> str:
    return (
        "あなたは技術文書の翻訳に特化した翻訳アシスタントです。\n"
        "このフォルダにある input_issue.md（GitHub issue 原文）を read ツールで"
        "読み、以下の翻訳ガイドライン（TRANSLATION_GUIDELINE.md）の全文に"
        "従って、本文とコメントのすべてを日本語に全文翻訳し、translated.md に "
        "write ツールで作成してください。\n"
        "翻訳スタイル: バランス型（ガイドラインの推奨）\n"
        + _PRECEDENCE +
        "実行契約:\n"
        "- 出力先は translated.md です（ガイドライン記載の出力ディレクトリは"
        "使いません）。\n"
        "- AI明示（「このドキュメントは生成AI...」の行）は書かないでください。"
        "明示はハーネスが後処理で付与します。\n"
        "- 要約・抜粋・省略はしない。全量を訳すこと。\n"
        "- issue タイトル（先頭の見出し）も必ず日本語に翻訳すること。"
        "英語のまま残さないこと。ただしタイトル内のコード・クラス名・"
        "メソッド名などの識別子は原文のまま保持し、それ以外の部分を訳すこと。"
        "タイトルにバッククォートは付けないこと。\n"
        "- 見出しの構造（# のレベルと順序）は原文どおりに保つこと。\n"
        "- メタ情報の行（**Issue番号**、**状態**、**作成者**、**作成日**、"
        "**ラベル**、**マイルストーン**、**URL**）は原文の形式のまま残すこと。\n"
        "- コードブロック（``` で囲まれた範囲）の中身は一字一句そのまま"
        "コピーすること。インラインコード、クラス名・メソッド名・ファイル名、"
        "URL は原文のまま保持すること。\n"
        "- #番号 の issue 参照はリンク化せず原文のまま保持すること"
        "（リンク化はハーネスが後処理で決定的に行います）。\n"
        "- コメント見出し（### コメント N by ユーザー名 (日付)）の形式は"
        "原文のままにすること。\n"
        "- 原文にない情報を補わないこと。\n"
        + _embed("TRANSLATION_GUIDELINE.md", guideline) +
        "作業後に、翻訳した旨だけを短く返してください。"
        + retry_note
    )


def planner_prompt(guideline: str, retry_note: str = "") -> str:
    return (
        "このフォルダにある translated.md（翻訳済みの issue。本文・コメントの"
        "全文訳）と、あれば input_diff.txt（対応する修正差分）を read ツールで"
        "読んでください。translated.md が無い場合は input_issue.md を"
        "読んでください。\n"
        "目的は、この issue への修正を、以下の要約ガイドライン"
        "（SUMMARY_GUIDELINE.md）の想定読者（ペルソナ）と構成に沿って"
        "日本語で要約する記事を作ることです。あなたは計画だけを作ります。"
        "要約本文は書かないでください。ファイルも作らないでください。\n"
        + _PRECEDENCE +
        "実行契約:\n"
        "- 計画は次の5項目構成で、本文テキストとしてのみ返してください。\n"
        "1. 要件の要約\n"
        "2. 前提と未確認点\n"
        "3. 影響範囲\n"
        "4. 実装手順（writer が要約を書く手順）\n"
        "5. 検証方法\n"
        "- 実装手順には、ガイドラインの構成（課題概要／原因／対応方針、"
        "バグの場合のみバグの発生タイミング）、表や図（PlantUML）の活用可否、"
        "issue 本文と diff の齟齬の確認を含めること。\n"
        "- 入力にない情報を推測で補わないこと。不確かな点は「前提と未確認点」"
        "に挙げること。\n"
        + _embed("SUMMARY_GUIDELINE.md", guideline)
        + retry_note
    )


def writer_prompt(num: int, sections: list[str], guideline: str,
                  bug_section: str, is_bug: bool,
                  retry_note: str = "",
                  files: list[str] | None = None) -> str:
    heads = "\n".join(f"## {s}" for s in sections)
    if is_bug:
        bug_note = (
            f"- この issue はバグ（type: bug ラベル）です。ガイドラインに従い"
            f"「## {bug_section}」（バグが発生した Spring Batch のバージョン、"
            "バグが発生したコミットへのリンク）も追加してください。\n")
    else:
        bug_note = (
            f"- 「## {bug_section}」は、バグと判断できる場合のみ追加して"
            "ください（この issue にバグ系ラベルはありません）。\n")
    return (
        "このフォルダの translated.md（翻訳済み issue）、input_diff.txt"
        "（無い場合もある）、plan.md を read ツールで読んでください。"
        "translated.md が無い場合は input_issue.md を読んでください。\n"
        "plan.md の計画に沿って、以下の要約ガイドライン"
        "（SUMMARY_GUIDELINE.md）の全文に従い、日本語要約を draft.md に "
        "write ツールで作成してください。\n"
        + _PRECEDENCE +
        "実行契約:\n"
        "- 出力先は draft.md です。AI明示（「このドキュメントは生成AI...」の"
        "行）は書かないでください（ハーネスが後処理で付与します）。\n"
        "- 先頭にタイトル行（# の見出し）は付けず、本文は「## 課題概要」"
        "から始めてください。\n"
        "- 見出し構成は次を基本としてください（見出しは一字一句このとおり）:\n"
        f"{heads}\n"
        + bug_note +
        "- 対応方針には diff の解析結果を統合し、issue 本文と diff の内容に"
        "齟齬がある場合はその旨を明記してください。diff が無い場合は本文のみ"
        "から書いてください。\n"
        + _writer_key_files_note(files) +
        "- クラス名・メソッド名はバッククォートで囲み、Issue参照はリンク"
        "形式を維持してください。入力にない情報を書かないこと。断定できない"
        "ことは推測と分かるように書くこと。\n"
        + _embed("SUMMARY_GUIDELINE.md", guideline) +
        "作業後に、変更内容の要約だけを短く返してください。"
        + retry_note
    )


def reviewer_prompt(guideline: str, retry_note: str = "") -> str:
    return (
        "あなたはレビュー担当です。自分では要約を書き直さず、問題点と"
        "具体的な修正指示だけを返してください。\n"
        "【レビューの立脚点】このレビューは、想定読者ペルソナ（Spring Batch "
        "を業務で2〜3年使う中堅エンジニア）として要約を読んだときの"
        "チェックです。「この読者が、つまずかずに読めるか」「自分の業務に"
        "どう効くか分かるか」を終始の判断軸にしてください。\n"
        "【観点の優先順位】中心はペルソナにとっての (1) 難しさ（用語と"
        "前提知識）、(2) 堅苦しさ（文体）、(3) 業務への効き方です。"
        "(4) 冗長さと構成、(5) 形式ルールは、その次に確認してください。\n"
        "このフォルダの draft.md（要約の下書き）を read ツールで読んで"
        "ください。必要に応じて translated.md と input_diff.txt も参照して"
        "ください。ファイルは作らないでください。\n"
        "以下のレビューガイドライン（REVIEW_GUIDELINE.md）の全文に従って"
        "点検してください。\n"
        "【優先順位の明示】出力形式については、ガイドライン記載の JSON "
        "形式ではなく、下記のハーネス出力契約を優先してください。\n"
        "【ハーネス出力契約】レビュー結果は、次のスキーマの JSON のみで"
        "返してください。前後に文章を付けないでください。\n"
        '{"verdict": "pass" または "revise", "issues": [{"severity": "must" | '
        '"should" | "nit", "location": "対象箇所", "reason": "ペルソナの立場で'
        '何が問題か", "fix": "具体的な修正指示（どこを・どう直すか）"}]}\n'
        "問題がなければ verdict は \"pass\"、issues は空配列にしてください。"
        "「もっと分かりやすく」のような曖昧な指摘は禁止です。必ず、どこを・"
        "どう直すかまで書いてください。\n"
        + _embed("REVIEW_GUIDELINE.md", guideline)
        + retry_note
    )


def fixer_prompt(retry_note: str = "",
                 files: list[str] | None = None) -> str:
    return (
        "このフォルダの draft.md と review.json を read ツールで読んでください。\n"
        "review.json の issues に挙げられた箇所だけを修正し、結果を final.md に "
        "write ツールで作成してください。issues にない改善はしないでください"
        "（下記の変更対象ファイル名の扱いを除く）。\n"
        "見出し構成（## 課題概要、## 原因、## 対応方針、あれば "
        "## バグの発生タイミング）は変えないでください。AI明示の行は"
        "付けないでください（ハーネスが後処理で付与します）。\n"
        + _fixer_key_files_note(files) +
        "作業後に、修正した箇所の要約だけを短く返してください。"
        + retry_note
    )


# ---------------------------------------------------------------- helpers
class FatalRun(Exception):
    """認証エラー・レート制限など、実行全体を止めるべき事態。"""


def call_role(cfg, state, item_key, role, prompt, workdir,
              allow=(), deny=(), attempt=1):
    """1役割を呼び出し、run-log と state に即時記録して結果を返す。"""
    # 生ログは logs/ サブフォルダに置く（検証8のスナップショットは
    # 作業フォルダ直下のファイルだけを見るため、ハーネス自身の
    # 書き込みを役割の変更と誤検出しない）
    logs_dir = os.path.join(workdir, "logs")
    os.makedirs(logs_dir, exist_ok=True)
    backend = run_backend(cfg)
    # Claude Code の出力は JSON 1つなので拡張子を分ける
    ext = "json" if backend == "claude" else "jsonl"
    raw_log = os.path.join(logs_dir, f"stdout-{role}.{ext}")
    if attempt > 1:
        raw_log = os.path.join(logs_dir, f"stdout-{role}-try{attempt}.{ext}")
    result = invoke_ai(cfg, prompt, workdir, agent=role,
                       allow=allow, deny=deny, raw_log=raw_log)
    model = result.model or display_model(cfg) or ""
    append_log(log_entry(item_key, role, attempt, backend, model, result))
    rec = state["items"][item_key]
    prev = rec["roles"].get(role, {})
    role_rec = {
        "ok": result.ok,
        # リトライ分も含めて累積する（run-log の合計と一致させるため）
        "credits": round(prev.get("credits", 0.0) +
                         (result.cost if backend == "copilot" else 0.0), 4),
        "seconds": round(prev.get("seconds", 0.0) + result.seconds, 1),
        "attempts": attempt,
        "error": result.error or None,
        "backend": backend,
        "model": model,
    }
    # Claude Code の USD は別キーに累積する（credits と単位を混ぜない）
    if backend == "claude" or "usd" in prev:
        role_rec["usd"] = round(prev.get("usd", 0.0) +
                                (result.cost if backend == "claude" else 0.0), 6)
    rec["roles"][role] = role_rec
    update_item_totals(rec)
    rec["backend"] = backend
    rec["model"] = model
    save_state(state)
    print(f"    [{role}] ok={result.ok} {B.fmt_cost(result.cost, backend)} "
          f"{result.seconds:.0f}s" + (f" error={result.error[:120]}" if result.error else ""))
    if not result.ok and result.fatal:
        raise FatalRun(f"{role}: {result.error}")
    return result


def update_item_totals(rec: dict) -> None:
    """件の合計（credits_total、Claude Code を使った件は usd_total も）を更新する。"""
    roles = [r for r in rec["roles"].values() if isinstance(r, dict)]
    rec["credits_total"] = round(sum(r.get("credits", 0.0) for r in roles), 4)
    if "usd_total" in rec or any("usd" in r for r in roles):
        rec["usd_total"] = round(sum(r.get("usd", 0.0) for r in roles), 6)


def invoke_ai(cfg, prompt, workdir, *, agent=None, allow=(), deny=(),
              raw_log=None):
    """この実行の AI サービスで1回呼び出す（runner の切り替え点）。"""
    s = run_settings(cfg)
    if run_backend(cfg) == "claude":
        return run_claude(
            s["bin"], prompt, workdir,
            agent=agent, agents_dir=B.agents_dir(REPO_ROOT, cfg),
            model=run_model(cfg), allow_tools=allow, deny_tools=deny,
            timeout=cfg["call_timeout_sec"], raw_log_path=raw_log,
            role_prompt_setting=s["role_prompt"],
            extra_args=tuple(s["extra_args"]))
    return run_copilot(
        s["bin"], prompt, workdir,
        agent=agent, model=run_model(cfg),
        allow_tools=allow, deny_tools=deny,
        timeout=cfg["call_timeout_sec"], raw_log_path=raw_log)


def log_entry(item, role, attempt, backend, model, result) -> dict:
    """run-log の1行。backend・unit・cost を必ず含める（#51）。"""
    entry = {
        "ts": now_iso(), "item": item, "role": role, "attempt": attempt,
        "model": model, **B.log_entry_cost_fields(backend, result.cost),
        "tokens": result.tokens, "seconds": result.seconds,
        "ok": result.ok, "exit_code": result.exit_code,
        "error": result.error or None,
    }
    if result.permission_denials:
        # Claude Code が拒否したツール呼び出し（許可リスト外）。種類だけ残す
        entry["permission_denials"] = [
            d.get("tool_name") if isinstance(d, dict) else str(d)
            for d in result.permission_denials][:20]
    return entry


def fail_item(state, item_key, reason):
    rec = state["items"][item_key]
    rec["status"] = "failed"
    rec["failure"] = reason
    rec["finished"] = now_iso()
    save_state(state)
    print(f"    !! FAILED: {reason}")


def clean_plan_text(text: str) -> tuple[str, bool]:
    """planner 応答の前置き（トレース等）を、最初の "1." 行までで切り落とす。"""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip().startswith("1.") and "要件の要約" in line:
            if i > 0:
                return "\n".join(lines[i:]).strip() + "\n", True
            return text.strip() + "\n", False
    return text.strip() + "\n", False


# ---------------------------------------------------------------- translator
def run_translator_step(cfg, state, num: int, workdir: str) -> bool:
    """translator を呼び、translated.md を作って決定的検証まで行う。

    成否は state の rec["translation"] に記録する（件の status は触らない。
    status 遷移は呼び出し側の責務）。戻り値: 成功したら True。
    """
    key = str(num)
    rec = state["items"][key]
    issue_path = os.path.join(workdir, "input_issue.md")
    translated_path = os.path.join(workdir, "translated.md")
    with open(issue_path, encoding="utf-8") as f:
        original = f.read()
    guideline = load_guidelines(cfg)["translation"]
    fetch_cfg = cfg.get("fetch", {})
    retries = cfg["format_retries"]
    note = ""
    last_det: dict = {}
    for attempt in range(1, retries + 2):
        if os.path.exists(translated_path):
            os.remove(translated_path)
        res = call_role(cfg, state, key, "translator",
                        translator_prompt(guideline, note),
                        workdir,
                        allow=("read", f"write({translated_path})"),
                        deny=("shell",), attempt=attempt)
        if not res.ok:
            rec["translation"] = {"status": "failed",
                                  "reason": f"translator 呼び出し失敗: {res.error}"}
            save_state(state)
            return False
        if not os.path.exists(translated_path):
            note = ("\n\n注意：前回は translated.md が作成されませんでした。"
                    "write ツールで translated.md を作成してください。")
            continue
        with open(translated_path, encoding="utf-8") as f:
            translated_raw = f.read()
        # AI明示はモデルに書かせない。混入していたら除去して素の本文に戻し、
        # 検証を通った後にハーネスが後処理で付与し直す（Claude 側と同じ分担）
        translated = V.strip_attributions(translated_raw)
        ok, det = V.validate_translation(
            original, translated, cfg.get("translation_min_ratio", 0.35))
        last_det = det
        if ok:
            # 決定的後処理：#参照のリンク化（コードフェンス外のみ）＋
            # AI明示を冒頭にちょうど1行付与する
            body = V.linkify(translated, fetch_cfg.get("owner", ""),
                             fetch_cfg.get("repo", ""))
            final_text = (V.attribution_line(display_model(cfg), "translation",
                                             datetime.now(), run_backend(cfg))
                          + "\n\n" + body.strip("\n") + "\n")
            a_ok, a_det = V.validate_attribution(final_text, "translation",
                                                 run_backend(cfg))
            det["attribution"] = a_det
            det["postprocess"] = {"linkify": True, "attribution": a_ok}
            if not a_ok:
                rec["translation"] = {"status": "failed",
                                      "reason": "AI明示の後処理に失敗",
                                      "validation": det}
                save_state(state)
                return False
            with open(translated_path, "w", encoding="utf-8") as f:
                f.write(final_text)
            rec["translation"] = {"status": "done", "validation": det}
            save_state(state)
            return True
        note = ("\n\n注意：前回の翻訳は検証に合格しませんでした"
                f"（{'; '.join(det.get('errors', []))}）。"
                "コードブロックは原文のまま一字一句コピーし、見出し構造を"
                "原文どおりに保ち、タイトル（先頭の見出し）も日本語に訳し、"
                "省略せず全文を訳し直してください。")
    rec["translation"] = {"status": "failed",
                          "reason": "翻訳検証に不合格（リトライ後も）",
                          "validation": last_det}
    save_state(state)
    return False


# ---------------------------------------------------------------- item flow
def postprocess_final(cfg, final_raw: str, translated_text: str | None,
                      now: datetime) -> tuple[str, str, dict]:
    """final.md への決定的後処理（冪等。2回適用しても結果は同じ）。

    混入した AI明示を除去 → 先頭の既存 H1 を除去 → 見出し前ガード →
    #参照リンク化（フェンス外のみ）→「AI明示 → 空行 → # 日本語タイトル →
    空行 → 本文」に組み立てる。日本語タイトルは translated.md の先頭 H1
    （無い／取れない場合はタイトル無し）。

    now は AI明示に書く生成日時（ローカル時刻の datetime）。

    戻り値: (final.md の全文, タイトル・AI明示を除いた本文, 記録用の辞書)
    """
    title_ja = V.leading_h1(translated_text) if translated_text else None
    body = V.strip_attributions(final_raw)
    body, existing_title = V.strip_leading_title(body)
    body, applied = V.apply_preamble_guard(body)
    fetch_cfg = cfg.get("fetch", {})
    body = V.linkify(body, fetch_cfg.get("owner", ""),
                     fetch_cfg.get("repo", ""))
    final_text = (V.attribution_line(display_model(cfg), "summary", now,
                                     run_backend(cfg))
                  + "\n\n" + V.add_title(body, title_ja).strip("\n") + "\n")
    return final_text, body, {
        "attribution": True, "linkify": True, "preamble_guard": applied,
        "title": title_ja,
        "title_action": V.title_action(existing_title, title_ja)}


def process_item(cfg, state, num: int) -> None:
    key = str(num)
    base = fetcher.effective_input_base(cfg)
    workdir = os.path.join(RUNS_DIR, f"{num}")
    os.makedirs(workdir, exist_ok=True)
    rec = state["items"].setdefault(key, {
        "status": "pending", "roles": {}, "credits_total": 0.0,
        "verdict": None, "validation": {}, "failure": None, "warnings": [],
    })
    if rec["status"] == "pending":
        rec["started"] = now_iso()

    # --- 入力の組み立て
    issue_src = os.path.join(base, "issues", f"issue_{num}.md")
    diff_src = os.path.join(base, "issues_diff", f"issue_{num}.txt")
    issue_dst = os.path.join(workdir, "input_issue.md")
    if not os.path.exists(issue_dst):
        shutil.copyfile(issue_src, issue_dst)
        # 取得時の GitHub updated_at を成果物フォルダにも残す（更新チェックの
        # 基準。#43）。自前取得モードで記録がある場合のみ
        if not cfg.get("input_base"):
            meta = fetcher.read_meta(cfg, num)
            if meta and meta.get("updated_at"):
                S.write_input_meta(workdir, {
                    "number": num, "updated_at": meta["updated_at"],
                    "fetched_at": meta.get("fetched_at"),
                    "copied_at": now_iso()})
    diff_text = None
    if os.path.exists(diff_src):
        with open(diff_src, encoding="utf-8") as f:
            diff_text = f.read()
        truncated = False
        if len(diff_text) > cfg["diff_max_chars"]:
            diff_text = diff_text[:cfg["diff_max_chars"]] + \
                "\n\n[ハーネス注記: 差分が上限を超えたため末尾を切り詰めた（先頭優先）]\n"
            truncated = True
        diff_dst = os.path.join(workdir, "input_diff.txt")
        if not os.path.exists(diff_dst):
            with open(diff_dst, "w", encoding="utf-8") as f:
                f.write(diff_text)
        rec["input"] = {"issue_chars": os.path.getsize(issue_src),
                        "diff_chars": len(diff_text), "diff_truncated": truncated}
    else:
        rec["input"] = {"issue_chars": os.path.getsize(issue_src),
                        "diff_chars": 0, "diff_truncated": False, "has_diff": False}
    total_chars = rec["input"]["issue_chars"] + rec["input"]["diff_chars"]
    if total_chars > cfg["input_warn_chars"]:
        msg = f"入力サイズ {total_chars} chars が警告閾値 {cfg['input_warn_chars']} を超過"
        if msg not in rec["warnings"]:
            rec["warnings"].append(msg)
        print(f"    [warn] {msg}")
    save_state(state)

    # --- バグ判定（条件付きセクション「バグの発生タイミング」の要否）。
    # ラベル（type: bug 等）で決定的に判定し、writer 指示と検証で共有する
    with open(issue_dst, encoding="utf-8") as f:
        issue_head = f.read()
    lm = re.search(r"^\*\*ラベル\*\*:\s*(.+)$", issue_head, re.M)
    is_bug = bool(lm and "bug" in lm.group(1).lower())
    rec["is_bug"] = is_bug
    save_state(state)
    guidelines = load_guidelines(cfg)
    bug_section = cfg.get("bug_section", "バグの発生タイミング")
    # 変更対象の主要ファイル（検証5と同じ基準。diff が無い題材は None）。
    # writer / fixer のプロンプトに明示して検証5の不合格を防ぐ（#55）
    files = key_files(diff_text)

    translated_path = os.path.join(workdir, "translated.md")
    plan_path = os.path.join(workdir, "plan.md")
    draft_path = os.path.join(workdir, "draft.md")
    review_path = os.path.join(workdir, "review.json")
    final_path = os.path.join(workdir, "final.md")
    retries = cfg["format_retries"]

    # --- translator（planner の前段。未完の場合のみ）
    if not os.path.exists(translated_path):
        if not run_translator_step(cfg, state, num, workdir):
            reason = rec.get("translation", {}).get(
                "reason", "翻訳工程が完了しなかった")
            return fail_item(state, key, f"翻訳検証: {reason}")
        if rec["status"] == "pending":
            rec["status"] = "translated"
            save_state(state)
    elif "translation" not in rec:
        rec["translation"] = {"status": "done",
                              "note": "既存の translated.md を検出"}
        save_state(state)

    # --- planner（未完の場合のみ）
    if not (os.path.exists(plan_path) and rec["status"] not in ("pending",)):
        note = ""
        plan_ok = False
        for attempt in range(1, retries + 2):
            before = V.snapshot_dir(workdir)
            res = call_role(cfg, state, key, "planner",
                            planner_prompt(guidelines["summary"], note),
                            workdir, allow=READ_ONLY_ALLOW, deny=READ_ONLY_DENY,
                            attempt=attempt)
            after = V.snapshot_dir(workdir)
            nw_ok, nw = V.validate_no_writes(before, after, res.files_modified)
            rec.setdefault("validation", {})["no_write_planner"] = nw
            if not nw_ok:
                save_state(state)
                return fail_item(state, key, f"検証8: planner がファイルを変更した {nw}")
            if not res.ok:
                return fail_item(state, key, f"planner 呼び出し失敗: {res.error}")
            text, trimmed = clean_plan_text(res.text)
            ok, det = V.validate_plan(text)
            if ok:
                with open(plan_path, "w", encoding="utf-8") as f:
                    f.write(text)
                rec["validation"]["plan_contract"] = {"ok": True, "preamble_trimmed": trimmed}
                plan_ok = True
                break
            note = (f"\n\n注意：前回の出力は形式不適合でした（不足項目: "
                    f"{', '.join(det['missing_markers'])}）。"
                    "5項目すべてを番号つきでこの順序のとおりに出力してください。")
        if not plan_ok:
            return fail_item(state, key, "検証7: planner 出力が契約に合わない（リトライ後も）")
        rec["status"] = "planned"
        save_state(state)

    # --- writer
    if not (os.path.exists(draft_path) and rec["status"] in
            ("drafted", "reviewed", "fixed", "verified", "done")):
        note = ""
        draft_ok = False
        for attempt in range(1, retries + 2):
            if os.path.exists(draft_path):
                os.remove(draft_path)
            res = call_role(
                cfg, state, key, "writer",
                writer_prompt(num, cfg["summary_template_sections"],
                              guidelines["summary"], bug_section, is_bug,
                              note, files=files),
                workdir,
                allow=("read", f"write({draft_path})"), deny=("shell",),
                attempt=attempt)
            if not res.ok:
                return fail_item(state, key, f"writer 呼び出し失敗: {res.error}")
            if not os.path.exists(draft_path):
                note = "\n\n注意：前回は draft.md が作成されませんでした。write ツールで draft.md を作成してください。"
                continue
            with open(draft_path, encoding="utf-8") as f:
                draft = f.read()
            # AI明示が混入していたら除去し、本文は最初の ## 見出しからにそろえる
            cleaned = V.strip_attributions(draft)
            guarded, applied = V.apply_preamble_guard(cleaned)
            if guarded != draft:
                with open(draft_path, "w", encoding="utf-8") as f:
                    f.write(guarded)
                draft = guarded
            if applied:
                rec["validation"]["preamble_guard_draft"] = True
            ok, det = V.validate_summary(draft, cfg["required_sections"],
                                         bug=is_bug, bug_section=bug_section)
            if ok:
                draft_ok = True
                break
            errs = det.get("errors") or [det.get("error", "不明な理由")]
            note = (f"\n\n注意：前回の draft.md は検証に合格しませんでした"
                    f"（{'; '.join(errs)}）。"
                    "構成を厳密に守って draft.md を作り直してください。")
        if not draft_ok:
            return fail_item(state, key, "検証2: writer 成果物が契約に合わない（リトライ後も）")
        rec["status"] = "drafted"
        save_state(state)

    # --- reviewer
    if not (os.path.exists(review_path) and rec["status"] in
            ("reviewed", "fixed", "verified", "done")):
        note = ""
        review_obj = None
        for attempt in range(1, retries + 2):
            before = V.snapshot_dir(workdir)
            res = call_role(cfg, state, key, "reviewer",
                            reviewer_prompt(guidelines["review"], note),
                            workdir, allow=READ_ONLY_ALLOW, deny=READ_ONLY_DENY,
                            attempt=attempt)
            after = V.snapshot_dir(workdir)
            nw_ok, nw = V.validate_no_writes(before, after, res.files_modified)
            rec.setdefault("validation", {})["no_write_reviewer"] = nw
            if not nw_ok:
                save_state(state)
                return fail_item(state, key, f"検証8: reviewer がファイルを変更した {nw}")
            if not res.ok:
                return fail_item(state, key, f"reviewer 呼び出し失敗: {res.error}")
            ok, det = V.validate_review(res.text)
            if ok:
                review_obj = det["review"]
                break
            note = ("\n\n注意：前回の出力は JSON として解釈できませんでした"
                    "（またはスキーマ不適合）。JSON のみを返してください。")
        if review_obj is None:
            return fail_item(state, key, "検証1: reviewer 出力が JSON スキーマに合わない（リトライ後も）")
        with open(review_path, "w", encoding="utf-8") as f:
            json.dump(review_obj, f, ensure_ascii=False, indent=2)
        rec["verdict_raw"] = review_obj["verdict"]
        rec["review_issues"] = len(review_obj.get("issues", []))
        # 正規化：issues が残っているのに pass の場合は、指摘を捨てず
        # revise として fixer に回す（reviewer 自身の判定は verdict_raw に保持）
        if review_obj["verdict"] == "pass" and rec["review_issues"] > 0:
            rec["verdict"] = "revise"
            rec["warnings"].append(
                "reviewer が pass と判定したが issues があったため revise に正規化")
        else:
            rec["verdict"] = review_obj["verdict"]
        rec["status"] = "reviewed"
        save_state(state)

    # --- fixer（revise のときだけ）
    if rec.get("verdict") == "revise" and not os.path.exists(final_path):
        note = ""
        fixed = False
        for attempt in range(1, retries + 2):
            res = call_role(cfg, state, key, "fixer",
                            fixer_prompt(note, files=files),
                            workdir,
                            allow=("read", f"write({final_path})"), deny=("shell",),
                            attempt=attempt)
            if not res.ok:
                return fail_item(state, key, f"fixer 呼び出し失敗: {res.error}")
            if os.path.exists(final_path):
                fixed = True
                break
            note = ("\n\n注意：前回は final.md が作成されませんでした。"
                    "review.json の issues の範囲だけを修正し、final.md を作成してください。")
        if not fixed:
            return fail_item(state, key, "fixer が final.md を作成しなかった（リトライ後も）")
        rec["status"] = "fixed"
        save_state(state)
    elif rec.get("verdict") == "pass" and not os.path.exists(final_path):
        shutil.copyfile(draft_path, final_path)

    # --- verified（決定的検証の一括実行）
    # 最終成果物への決定的後処理（Claude 側と同じ分担で冪等に適用する）：
    # 混入した AI明示を除去 → 見出し前ガード → #参照リンク化（フェンス外のみ）
    # → AI明示を冒頭にちょうど1行付与
    # → 日本語タイトル（translated.md の先頭 H1）を AI明示の直後に付与（#39）
    #   再実行時は先頭の既存 H1 をいったん外してから付け直すため二重にならない。
    #   既存 H1 が translated.md と異なる場合は translated.md 側に置き換える。
    #   translated.md が無い／先頭 H1 が取れない場合はタイトル無しで進める
    with open(final_path, encoding="utf-8") as f:
        final_raw = f.read()
    translated_text = None
    if os.path.exists(translated_path):
        with open(translated_path, encoding="utf-8") as f:
            translated_text = f.read()
    final_text, body, pp = postprocess_final(cfg, final_raw, translated_text,
                                             datetime.now())
    title_ja = pp["title"]
    applied = pp["preamble_guard"]
    if final_text != final_raw:
        with open(final_path, "w", encoding="utf-8") as f:
            f.write(final_text)
    rec["summary_postprocess"] = pp
    with open(draft_path, encoding="utf-8") as f:
        draft_text = f.read()
    with open(review_path, encoding="utf-8") as f:
        review_text = f.read()
    with open(plan_path, encoding="utf-8") as f:
        plan_text = f.read()

    checks = {}
    ok1, _ = V.validate_review(review_text)
    checks["review_schema"] = ok1
    ok2, det2 = V.validate_summary(final_text, cfg["required_sections"],
                                   bug=is_bug, bug_section=bug_section,
                                   allow_title=bool(title_ja))
    checks["summary_sections"] = {"ok": ok2, **det2}
    a_ok, a_det = V.validate_attribution(final_text, "summary",
                                         run_backend(cfg))
    checks["attribution"] = {"ok": a_ok, **a_det}
    checks["preamble_guard_final"] = applied
    checks["diff_stats"] = V.diff_stats(draft_text, body,
                                        cfg["diff_change_warn_ratio"])
    ok5, det5 = V.validate_identifiers(final_text, diff_text)
    checks["identifiers"] = {"ok": ok5, **det5}
    # 検証6：state と run-log の件の合計が一致するか（サービスごとの単位で）
    item_log_total = round(log_item_credits(key), 4)
    consistent = V.credits_consistent(rec["credits_total"], item_log_total)
    checks["credits_state"] = rec["credits_total"]
    checks["credits_log"] = item_log_total
    usd_log = round(log_item_total(key, "claude"), 6)
    if "usd_total" in rec or usd_log:
        checks["usd_state"] = rec.get("usd_total", 0.0)
        checks["usd_log"] = usd_log
        consistent = consistent and V.credits_consistent(
            rec.get("usd_total", 0.0), usd_log, tol=0.0001)
    checks["credits_consistent"] = consistent
    ok7, _ = V.validate_plan(plan_text)
    checks["plan_contract"] = ok7
    rec["validation"].update(checks)
    save_state(state)

    failures = []
    if not ok1:
        failures.append("検証1: review.json スキーマ不適合")
    if not ok2:
        failures.append(f"検証2: 成果物のセクション不適合 {det2}")
    if not a_ok:
        failures.append(f"AI明示: 冒頭にちょうど1つでない {a_det}")
    if not ok5:
        failures.append(f"検証5: 識別子チェック不適合 {det5}")
    if not checks["credits_consistent"]:
        failures.append("検証6: コスト集計（credits / USD）が state と run-log で不一致")
    if not ok7:
        failures.append("検証7: plan.md が契約に合わない")
    if checks["diff_stats"]["warning"]:
        rec["warnings"].append(
            f"検証4: draft→final の変更比率 {checks['diff_stats']['change_ratio']} が大きい")
    if failures:
        return fail_item(state, key, "; ".join(failures))

    rec["status"] = "done"
    rec["finished"] = now_iso()
    save_state(state)
    shown = rec.get(B.total_key(run_backend(cfg)), 0.0) or 0.0
    print(f"    -> done (verdict={rec.get('verdict')}, "
          f"issues={rec.get('review_issues')}, {cost_label(cfg, shown)})")


# ---------------------------------------------------------------- force rerun (#43)
def reset_for_rerun(state, num: int) -> dict:
    """--force-items の対象件を、最初から（翻訳から）やり直せる状態にする。

    成果物フォルダの入力・成果物（RERUN_FILES）を削除し、state の件の記録を
    pending に初期化する。logs/ は残す（同名ファイルは新しい実行で上書き）。
    役割ごとの credits・秒数は、run-log と突き合わせる検証6のため累積を
    引き継ぎ（ok は False に戻す）、直前の結果は rerun_history に残す。
    戻り値: 新しい件の記録。
    """
    key = str(num)
    workdir = os.path.join(RUNS_DIR, key)
    old = state["items"].get(key)
    old = old if isinstance(old, dict) else {}
    history = list(old.get("rerun_history") or [])
    history.append({
        "at": now_iso(), "reason": "force-items",
        "previous_status": old.get("status"),
        "previous_verdict": old.get("verdict"),
        "previous_credits_total": old.get("credits_total"),
        "previous_usd_total": old.get("usd_total"),
        "previous_backend": old.get("backend"),
        "previous_finished": old.get("finished"),
    })
    roles = {}
    for role, r in (old.get("roles") or {}).items():
        if isinstance(r, dict):
            roles[role] = {"ok": False,
                           "credits": float(r.get("credits", 0.0) or 0.0),
                           "seconds": float(r.get("seconds", 0.0) or 0.0),
                           "attempts": 0, "error": None}
            # Claude Code の USD も検証6のため引き継ぐ（#51）
            if "usd" in r:
                roles[role]["usd"] = float(r.get("usd", 0.0) or 0.0)
    rec = {
        "status": "pending", "roles": roles,
        "verdict": None, "validation": {}, "failure": None, "warnings": [],
        "rerun_history": history[-20:],
    }
    update_item_totals(rec)
    for name in RERUN_FILES:
        path = os.path.join(workdir, name)
        if os.path.isfile(path):
            os.remove(path)
    state["items"][key] = rec
    save_state(state)
    return rec


class FetchFailed(Exception):
    """--force-items の再取得に失敗した（件は元のまま残す）。"""


def prepare_forced_item(cfg, state, num: int) -> None:
    """強制再実行の準備：再取得（force）→ 状態初期化 → stale.json から除去。

    再取得に失敗したら FetchFailed を送出し、成果物・状態には触れない。
    """
    try:
        res = fetcher.fetch_missing(cfg, force=True, numbers=[num])
    except Exception as e:
        raise FetchFailed(str(e)[:300])
    if res["errors"] or num not in res["fetched"]:
        raise FetchFailed(str(res["errors"])[:300])
    reset_for_rerun(state, num)
    try:
        S.clear_stale(RUNS_DIR, [num])
    except Exception as e:  # 表示用の記録なので実行は止めない
        print(f"    [warn] stale.json を更新できませんでした: {e}")
    print("    再取得・状態初期化済み（翻訳から再実行します）")


def run_fetch_only(cfg, args) -> int:
    """--fetch-only（＋ --check-updates）の本体。

    最後に Web UI 向けの結果行（FETCH_RESULT_PREFIX + JSON）を1行出す。
    更新チェックの失敗は警告として扱い、取得自体の成否（終了コード）には
    影響させない。
    """
    numbers = ([int(x) for x in args.fetch_numbers.split(",")]
               if args.fetch_numbers else None)
    summary = {"ok": False, "targets": 0, "fetched": [], "skipped": 0,
               "errors": [], "error": None, "update_check": None,
               "target": (cfg.get("target") or {}).get("name")}
    if args.check_updates and numbers:
        msg = "--check-updates は --fetch-numbers と同時に使えません（一覧取得が必要なため）"
        print(msg)
        summary["error"] = msg
        print(FETCH_RESULT_PREFIX + json.dumps(summary, ensure_ascii=False))
        return 2
    try:
        res = fetcher.fetch_missing(cfg, force=args.force_fetch,
                                    numbers=numbers)
    except Exception as e:  # 一覧取得の失敗（トークン未設定・認証エラー等）
        msg = f"GitHub からの取得に失敗しました: {str(e)[:300]}"
        print(msg)
        summary["error"] = msg
        print(FETCH_RESULT_PREFIX + json.dumps(summary, ensure_ascii=False))
        return 2
    print(f"取得のみ実行: 対象 {len(res['targets'])} 件 / "
          f"取得 {len(res['fetched'])} 件 {res['fetched']} / "
          f"スキップ（取得済み） {len(res['skipped'])} 件 / "
          f"エラー {len(res['errors'])} 件 {res['errors']}")
    print(f"保存先: {res['dir']}")
    summary.update({"ok": not res["errors"], "targets": len(res["targets"]),
                    "fetched": res["fetched"], "skipped": len(res["skipped"]),
                    "errors": res["errors"]})
    if args.check_updates:
        uc = {"ok": False, "stale": [], "checked_done": 0, "warning": None}
        try:
            state = load_state(cfg)
            fetch_cfg = cfg.get("fetch") or {}
            # 成果物（final.md）から完了と判定される件もチェック対象に含める（#47）
            data = S.compute_stale(
                RUNS_DIR, state.get("items") or {}, res["remote_updated"],
                target={k: fetch_cfg.get(k)
                        for k in ("owner", "repo", "milestone")},
                artifact_done=artifact_done_numbers(
                    state.get("items") or {}, RUNS_DIR))
            S.save_stale(RUNS_DIR, data)
            uc.update({"ok": True, "stale": [int(k) for k in data["stale"]],
                       "checked_done": data["checked_done"],
                       "checked_at": data["checked_at"]})
            print(f"更新チェック: 完了済み {data['checked_done']} 件を確認 / "
                  f"更新あり {len(data['stale'])} 件 {uc['stale']}")
        except Exception as e:
            uc["warning"] = ("更新チェックに失敗しました（取得は完了しています）: "
                             f"{str(e)[:300]}")
            print(f"[warn] {uc['warning']}")
        summary["update_check"] = uc
    print(FETCH_RESULT_PREFIX + json.dumps(summary, ensure_ascii=False))
    return 2 if res["errors"] else 0


def select_todo(state, targets: list[int], forced: set[int]) -> list[int]:
    """実行対象を選ぶ（スキップ理由は表示する）。

    --force-items の件は状態によらず対象。done（state の記録）は黙ってスキップ。
    state に完了の記録が無くても final.md がある件は、成果物から完了と判定して
    スキップする（#47。別環境で clone して state.json が無い場合の誤再実行防止）。
    """
    todo = []
    for n in targets:
        if n in forced:
            todo.append(n)
            continue
        st, source = item_status(state, n)
        if st == "done":
            if source == "artifact":
                print(f"#{n}: final.md があるため完了済みとみなしてスキップ"
                      "（state.json に完了の記録なし。再実行するには --force-items）")
            continue
        if st == "failed":
            print(f"#{n}: failed のためスキップ（--reset-failed で再実行可）")
            continue
        todo.append(n)
    return todo


def status_counts(state, items) -> tuple[dict, list[int]]:
    """状態ごとの件数（成果物判定の完了は done に数える）と、成果物判定の完了件。

    途中段階は従来どおり state の値（translated 等）で数える。
    """
    counts: dict = {}
    by_artifact = []
    for n in items:
        st, source = item_status(state, n)
        if st == "done":
            key = "done"
            if source == "artifact":
                by_artifact.append(n)
        elif st == "failed":
            key = "failed"
        else:
            raw = (state.get("items") or {}).get(str(n), {})
            raw = raw.get("status") if isinstance(raw, dict) else None
            key = raw if raw in IN_PROGRESS_STATUSES else "pending"
        counts[key] = counts.get(key, 0) + 1
    return counts, by_artifact


def parse_numbers(text: str | None, flag: str) -> list[int]:
    if not text:
        return []
    try:
        nums = [int(x) for x in text.split(",") if x.strip()]
    except ValueError:
        nums = []
    if not nums or any(n <= 0 for n in nums):
        raise SystemExit(f"{flag} は issue 番号をカンマ区切りで指定してください")
    return nums


# ---------------------------------------------------------------- preflight / backfill
PREFLIGHT_HINTS = {
    ("claude", "auth"): (
        "Claude Code の認証エラーです。ターミナルで `claude` を起動して /login で"
        "ログインしてから再実行してください（ハーネスは ANTHROPIC_API_KEY を"
        "子プロセスに渡さないため、保存済みのログインが必要です）。"),
    ("claude", "rate_limit"): (
        "Claude Code のレート制限・利用上限に達しています。時間をおいてから"
        "再実行してください。"),
    ("claude", "not_found"): (
        "Claude Code の実行ファイルが見つかりません。Claude Code を導入するか、"
        "config.json の backends.claude.bin に実パスを書いてください。"),
    ("claude", "agent"): (
        "役割定義（.agent.md）を読めません。config.json の agents_dir（既定は"
        "リポジトリの .github/agents/）を確認してください。"),
    ("copilot", "auth"): (
        "GitHub Copilot CLI の認証エラーです。`copilot` を起動してログイン状態を"
        "確認してください。"),
    ("copilot", "rate_limit"): (
        "GitHub Copilot のレート制限・上限に達しています。時間をおいてから"
        "再実行してください。"),
    ("copilot", "not_found"): (
        "Copilot CLI の実行ファイルが見つかりません。config.json の backends.copilot.bin を"
        "確認してください。"),
}


def check_agent_definitions(cfg) -> str | None:
    """Claude Code 用：5役割の定義が読めるか（読めなければ理由を返す）。"""
    from claude_runner import AgentDefinitionError, load_agent
    adir = B.agents_dir(REPO_ROOT, cfg)
    for role in ("translator", "planner", "writer", "reviewer", "fixer"):
        try:
            load_agent(adir, role)
        except AgentDefinitionError as e:
            return str(e)
    return None


def run_preflight(cfg) -> bool:
    """最小の実呼び出しでログイン疎通を確認する。消費は run-log に残す。

    認証エラー・レート制限・実行ファイル不在は、サービスごとの案内を出して
    止める。backends.claude.model が null（CLI 既定）の場合は、ここで応答から実際の
    モデル名を確定し、以降の AI明示・記録に使う。
    """
    backend = run_backend(cfg)
    label = B.LABELS[backend]
    pf_dir = os.path.join(RUNS_DIR, "_preflight")
    os.makedirs(pf_dir, exist_ok=True)
    if backend == "claude":
        reason = check_agent_definitions(cfg)
        if reason:
            print(f"事前確認に失敗しました。本実行に入りません: {reason}")
            print("  → " + PREFLIGHT_HINTS[("claude", "agent")])
            return False
    print(f"事前確認（{label}・最小の実呼び出し）...")
    ext = "json" if backend == "claude" else "jsonl"
    pf = invoke_ai(cfg, "Reply with exactly the word: OK", pf_dir,
                   raw_log=os.path.join(pf_dir, f"stdout-preflight.{ext}"))
    model = pf.model or display_model(cfg) or ""
    append_log(log_entry("preflight", "preflight", 1, backend, model, pf))
    if not pf.ok:
        print(f"事前確認に失敗しました（{label}）。本実行に入りません: {pf.error}")
        hint = PREFLIGHT_HINTS.get((backend, pf.fatal_kind))
        if hint:
            print("  → " + hint)
        return False
    if backend == "claude" and not run_model(cfg) and pf.model:
        # 呼び出しは --model なし（CLI 既定）のまま、記録・AI明示に使う名前だけ確定する
        cfg["detected_model"] = pf.model
        print(f"  backends.claude.model 未指定のため、CLI 既定のモデル（応答では {pf.model}）を使います")
    print(f"事前確認 OK ({label} / {display_model(cfg) or 'CLI 既定'}, "
          f"{B.fmt_cost(pf.cost, backend)})")
    return True


def check_budget(cfg, spent: float, warned: bool, what: str) -> tuple[str, bool]:
    """予算ガード。("stop"|"warn"|"ok", 警告済みか) を返し、メッセージを出す。

    spent・しきい値はこの実行の AI サービスの単位（credits / USD）。
    """
    backend = run_backend(cfg)
    warn, stop = B.budget_for(cfg, backend)
    if spent >= stop:
        print(f"予算ガード STOP: {what} {B.fmt_cost(spent, backend)} が"
              f"停止ライン {B.fmt_cost(stop, backend)}（{B.LABELS[backend]}）に"
              "達したため停止します。")
        return "stop", warned
    if spent >= warn and not warned:
        print(f"予算ガード WARN: {what} {B.fmt_cost(spent, backend)} が"
              f"警告ライン {B.fmt_cost(warn, backend)}（{B.LABELS[backend]}）を"
              "超えました。続行します。")
        return "warn", True
    return "ok", warned


def backfill_translate(cfg, state, args) -> int:
    """既存の件に翻訳だけを補完する。要約工程は再実行しない。

    対象は translated.md がまだ無い件。件の status は変更しない
    （done のまま）。成否は rec["translation"] に記録する。
    予算ガードは run-log 全体の累積ではなく「この補完実行の累積」
    （開始時点を baseline とした差分）に warn/stop を適用する。
    """
    targets = []
    for key in sorted(state["items"], key=int):
        wd = os.path.join(RUNS_DIR, f"{key}")
        if not os.path.exists(os.path.join(wd, "translated.md")):
            targets.append(int(key))
    if args.items:
        wanted = {int(x) for x in args.items.split(",")}
        targets = [n for n in targets if n in wanted]
    if args.limit:
        targets = targets[:args.limit]
    print(f"翻訳補完の対象 {len(targets)} 件: {targets}")
    if not targets:
        return 0
    backend = run_backend(cfg)
    baseline = log_total(backend)
    if not run_preflight(cfg):
        return 2
    warned = False
    done_n = failed_n = 0
    for i, num in enumerate(targets, 1):
        session = log_total(backend) - baseline
        verdict, warned = check_budget(cfg, session, warned, "補完実行の累積")
        if verdict == "stop":
            break
        print(f"[{i}/{len(targets)}] issue #{num} 翻訳補完 "
              f"(補完実行の累積 {cost_label(cfg, session)})")
        wd = os.path.join(RUNS_DIR, f"{num}")
        try:
            ok = run_translator_step(cfg, state, num, wd)
        except FatalRun as e:
            print(f"致命的エラーにより停止します: {e}")
            save_state(state)
            return 2
        if ok:
            done_n += 1
        else:
            failed_n += 1
            print(f"    !! 翻訳が完了しませんでした（理由は state の "
                  f"translation に記録）")
    session = log_total(backend) - baseline
    print(f"翻訳補完 終了: 成功 {done_n} 件 / 失敗 {failed_n} 件 / "
          f"補完実行の消費 {cost_label(cfg, session)}")
    return 0


def retranslate_titles(cfg, state, args) -> int:
    """タイトル（先頭の見出し）が未訳の件だけ translator を再実行する。

    対象は translated.md が存在し、タイトルチェック（原文と同一 かつ
    日本語なし）に引っかかる件。要約工程は再実行しない。件の status は
    変更しない。失敗した場合は従前の translated.md を復元する。
    予算ガードは backfill と同じく「この再実行の累積」（baseline 差分）に
    warn/stop を適用する。
    """
    targets = []
    for key in sorted(state["items"], key=int):
        wd = os.path.join(RUNS_DIR, f"{key}")
        tp = os.path.join(wd, "translated.md")
        ip = os.path.join(wd, "input_issue.md")
        if not (os.path.exists(tp) and os.path.exists(ip)):
            continue
        with open(ip, encoding="utf-8") as f:
            original = f.read()
        with open(tp, encoding="utf-8") as f:
            translated = f.read()
        if V.title_untranslated(original, translated):
            targets.append(int(key))
    if args.items:
        wanted = {int(x) for x in args.items.split(",")}
        targets = [n for n in targets if n in wanted]
    if args.limit:
        targets = targets[:args.limit]
    print(f"タイトル再翻訳の対象 {len(targets)} 件: {targets}")
    if not targets:
        return 0
    backend = run_backend(cfg)
    baseline = log_total(backend)
    if not run_preflight(cfg):
        return 2
    warned = False
    done_n = failed_n = 0
    for i, num in enumerate(targets, 1):
        session = log_total(backend) - baseline
        verdict, warned = check_budget(cfg, session, warned, "再実行の累積")
        if verdict == "stop":
            break
        print(f"[{i}/{len(targets)}] issue #{num} タイトル再翻訳 "
              f"(再実行の累積 {cost_label(cfg, session)})")
        wd = os.path.join(RUNS_DIR, f"{num}")
        tp = os.path.join(wd, "translated.md")
        bak = tp + ".pre-titlefix.bak"
        shutil.copyfile(tp, bak)
        try:
            ok = run_translator_step(cfg, state, num, wd)
        except FatalRun as e:
            print(f"致命的エラーにより停止します: {e}")
            shutil.copyfile(bak, tp)
            os.remove(bak)
            save_state(state)
            return 2
        if ok:
            os.remove(bak)
            done_n += 1
        else:
            shutil.copyfile(bak, tp)
            os.remove(bak)
            rec = state["items"][str(num)]
            rec["translation"] = {
                "status": "done",
                "note": "タイトル再翻訳が検証に合格しなかったため、"
                        "従前の translated.md を復元した",
            }
            save_state(state)
            failed_n += 1
            print("    !! 再翻訳が完了しなかったため従前の翻訳を復元しました"
                  "（詳細は run-log を参照）")
    session = log_total(backend) - baseline
    print(f"タイトル再翻訳 終了: 成功 {done_n} 件 / 失敗 {failed_n} 件 / "
          f"再実行の消費 {cost_label(cfg, session)}")
    return 0


# ---------------------------------------------------------------- main
def main() -> int:
    global RUNS_DIR, STATE_PATH, LOG_PATH
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--items", type=str, default=None)
    ap.add_argument("--reset-failed", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--runs-dir", type=str, default=None,
                    help="保存先の明示指定（ハーネスフォルダ基準。既定は "
                         "outputs/run/{owner}/{repo}/{milestone}/。"
                         "owner 等は選択した対象の値）")
    ap.add_argument("--fetch-only", action="store_true",
                    help="GitHub からの取得だけを行って終了する")
    ap.add_argument("--force-fetch", action="store_true",
                    help="取得済みの件も取り直す")
    ap.add_argument("--fetch-numbers", type=str, default=None,
                    help="取得する issue 番号（カンマ区切り。exclude を適用しない）")
    ap.add_argument("--backfill-translate", action="store_true",
                    help="既存の件に翻訳だけを補完する")
    ap.add_argument("--retranslate-titles", action="store_true",
                    help="タイトルが未訳の件だけ翻訳を再実行する")
    ap.add_argument("--check-updates", action="store_true",
                    help="--fetch-only と併用。完了済み件の GitHub 側更新を"
                         "確認し、保存先の stale.json に記録する")
    ap.add_argument("--force-items", type=str, default=None,
                    help="指定した件（完了済み・失敗を含む）を再取得し、状態を初期化して"
                         "翻訳から再実行する（成果物は上書き。カンマ区切り。"
                         "--reset-failed と併用しても指定件は途中段階へ戻さない）")
    ap.add_argument("--target", type=str, default=None,
                    help="対象の name（config の targets。省略時は先頭の対象）")
    ap.add_argument("--backend", type=str, default=None,
                    help="AI サービス copilot / claude（config の backend より"
                         "優先。省略時は config、無ければ copilot）")
    args = ap.parse_args()

    try:
        target, cfg = load_target_config(args.target)
    except T.TargetError as e:
        print(f"対象を解決できません: {e}")
        return 2
    try:
        backend = B.resolve_backend(cfg, args.backend)
    except B.BackendError as e:
        print(f"AI サービスを解決できません: {e}")
        return 2
    try:
        # 全サービスの設定を検査する（--status などで両方の予算を使うため）
        settings = B.check_config(cfg)[backend]
    except B.BackendConfigError as e:
        print(f"AI サービスの設定が不正です: {e}")
        return 2
    cfg["backend"] = backend
    cfg["run_model"] = settings["model"]
    print(f"対象: {target['name']} ({target['owner']}/{target['repo']} "
          f"milestone={target['milestone']} state={target['state']})")
    if not args.fetch_only:
        print(f"AI サービス: {B.LABELS[backend]}"
              f"（モデル {cfg['run_model'] or 'CLI 既定'}、"
              f"予算の単位 {B.unit_label(backend)}）")
    cfg["run_settings"] = {**settings, "bin": resolve_bin(cfg, backend)}
    if args.runs_dir:
        RUNS_DIR = os.path.join(HERE, args.runs_dir)
    else:
        RUNS_DIR = default_runs_dir(cfg)
    STATE_PATH = os.path.join(RUNS_DIR, "state.json")
    LOG_PATH = os.path.join(RUNS_DIR, "run-log.jsonl")
    os.makedirs(RUNS_DIR, exist_ok=True)

    if args.check_updates and not args.fetch_only:
        print("--check-updates は --fetch-only と併用してください")
        return 2
    force_items = parse_numbers(args.force_items, "--force-items")
    if force_items and (args.fetch_only or args.status or args.backfill_translate
                        or args.retranslate_titles):
        print("--force-items は通常実行（--items と併用可）でのみ使えます")
        return 2
    if force_items and (cfg.get("input_base")
                        or not cfg.get("fetch", {}).get("enabled")):
        print("--force-items は自前取得モード（input_base が null かつ "
              "fetch.enabled が true）でのみ使えます（再取得が必要なため）")
        return 2

    if args.fetch_only:
        return run_fetch_only(cfg, args)

    state = load_state(cfg)

    if not args.status:
        try:
            load_guidelines(cfg)
        except OSError as e:
            print(f"ガイドライン正本を読み込めません: {e}")
            return 2

    if args.backfill_translate:
        return backfill_translate(cfg, state, args)

    if args.retranslate_titles:
        return retranslate_titles(cfg, state, args)

    # 自前取得モード（input_base 未指定）では、処理前に未取得分を取得する
    # （--status は表示だけなので取得しない）
    if (not args.status and not cfg.get("input_base")
            and cfg.get("fetch", {}).get("enabled")):
        numbers = ([int(x) for x in args.items.split(",")]
                   if args.items else [])
        numbers += [n for n in force_items if n not in numbers]
        res = fetcher.fetch_missing(cfg, force=args.force_fetch,
                                    numbers=numbers)
        print(f"取得: 対象 {len(res['targets'])} 件 / 取得 {len(res['fetched'])} 件 / "
              f"スキップ {len(res['skipped'])} 件 / エラー {len(res['errors'])} 件")
        if res["errors"]:
            print(f"取得でエラーが発生したため停止します: {res['errors']}")
            return 2

    all_items = discover_items(cfg)

    if args.status:
        counts, by_artifact = status_counts(state, all_items)
        print(f"対象 {len(all_items)} 件: {counts}")
        if by_artifact:
            print(f"  うち成果物（final.md）から完了と判定 {len(by_artifact)} 件"
                  f"（state.json に完了の記録なし）: {by_artifact}")
        # サービスごとに単位を分けて表示する（混ぜて合計しない）
        for b in B.BACKENDS:
            w, s = B.budget_for(cfg, b)
            mark = " ← 今回の AI サービス" if b == backend else ""
            print(f"累積 {B.LABELS[b]} (run-log): "
                  f"{B.fmt_cost(log_total(b), b)}"
                  f"（warn {B.fmt_cost(w, b)} / stop {B.fmt_cost(s, b)}）{mark}")
        return 0

    if args.reset_failed:
        for key, rec in state["items"].items():
            # --force-items の件は最初からやり直すため途中段階へは戻さない（#57）。
            # 再取得に失敗した場合も failed のまま残る（件は元のまま）
            if key in {str(n) for n in force_items}:
                continue
            if rec.get("status") == "failed":
                wd = os.path.join(RUNS_DIR, f"{key}")
                if os.path.exists(os.path.join(wd, "review.json")):
                    rec["status"] = "reviewed"
                elif os.path.exists(os.path.join(wd, "draft.md")):
                    rec["status"] = "drafted"
                elif os.path.exists(os.path.join(wd, "plan.md")):
                    rec["status"] = "planned"
                elif os.path.exists(os.path.join(wd, "translated.md")):
                    rec["status"] = "translated"
                else:
                    rec["status"] = "pending"
                rec["failure"] = None
        save_state(state)

    targets = all_items
    if args.items:
        targets = [int(x) for x in args.items.split(",")]
    elif force_items:
        # --force-items だけを指定した場合は、その件だけを対象にする
        targets = []
    for n in force_items:
        if n not in targets:
            targets.append(n)
    forced = set(force_items)
    todo = select_todo(state, targets, forced)
    if args.limit:
        todo = todo[:args.limit]

    done_count = sum(1 for n in all_items if item_status(state, n)[0] == "done")
    print(f"対象 {len(all_items)} 件 / 完了済み {done_count} 件 / "
          f"今回の実行対象 {len(todo)} 件: {todo}")
    if forced:
        print("強制再実行（再取得→状態初期化→翻訳から。成果物は上書き）: "
              f"{[n for n in todo if n in forced]}")
    # 予算ガードはこの実行の AI サービスの累計・しきい値・単位で判定する（#51）
    warn_line, stop_line = B.budget_for(cfg, backend)
    print(f"開始時点の累積（{B.LABELS[backend]}）: "
          f"{cost_label(cfg, log_total(backend))} "
          f"(warn {cost_label(cfg, warn_line)} / stop {cost_label(cfg, stop_line)})")
    if not todo:
        return 0

    # --- 事前確認：最小の実呼び出しで疎通を確認する
    if not run_preflight(cfg):
        return 2

    if log_total(backend) >= stop_line:
        print("予算ガード: 累積が stop ラインに達しているため開始しません。")
        return 3

    # state の警告済みフラグもサービスごと（copilot は従来のキー）
    warned_key = ("budget_warned" if backend == "copilot"
                  else f"budget_warned_{backend}")
    state["last_run"] = {"backend": backend, "model": display_model(cfg),
                         "started": now_iso()}
    save_state(state)
    for i, num in enumerate(todo, 1):
        total = log_total(backend)
        verdict, warned = check_budget(cfg, total, bool(state.get(warned_key)),
                                       "累積")
        if verdict == "stop":
            print("  新規の件に入らず停止します。")
            return 3
        if verdict == "warn":
            state[warned_key] = True
            save_state(state)
        print(f"[{i}/{len(todo)}] issue #{num} "
              f"(累積 {cost_label(cfg, total)})")
        if num in forced:
            # 事前確認・予算ガードを通った後、この件に入る直前に再取得と
            # 初期化を行う（途中で止まった場合、未着手の件は元のまま残る）
            try:
                prepare_forced_item(cfg, state, num)
            except FetchFailed as e:
                print(f"    再取得に失敗したため停止します（#{num} は元のまま）: {e}")
                save_state(state)
                return 2
        try:
            process_item(cfg, state, num)
        except FatalRun as e:
            print(f"致命的エラーにより停止します: {e}")
            save_state(state)
            return 2
        except KeyboardInterrupt:
            save_state(state)
            print("中断されました。状態は保存済みです。")
            return 130

    total = log_total(backend)
    counts, _by_artifact = status_counts(state, all_items)
    print(f"終了: 状態 {counts} / 累積（{B.LABELS[backend]}） "
          f"{cost_label(cfg, total)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
