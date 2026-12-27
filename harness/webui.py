"""要約状況確認 Web UI（ステップ2：一覧＋成果物閲覧）。

設計は docs/webui-design.md に従う。Python 標準ライブラリのみで、
127.0.0.1 にバインドするローカル専用サーバ。状態の正本は従来どおり
state.json と成果物フォルダに置き、Web UI 専用の DB は持たない。

ステップ1：GET /（一覧画面）と GET /api/issues。
ステップ2：GET /api/issues/<番号>/artifact?name=<ファイル名>（設計 §5）と
一覧画面の成果物表示ペイン（生テキスト表示。設計 §10）。
実行指示（POST /api/run）はステップ3で、起動時ランダムトークンを
X-WebUI-Token ヘッダで要求する方式を予定している（設計 §7）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import fetcher  # noqa: E402
import harness as H  # noqa: E402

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
STATUS_LABELS = {"done": "完了", "failed": "失敗", "pending": "未要約"}
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}
# 番号は ASCII 数字のみ（str.isdigit は全角・他言語の数字も通すため使わない）
ARTIFACT_PATH_RE = re.compile(r"/api/issues/([0-9]{1,9})/artifact", re.ASCII)
ARTIFACT_MAX_BYTES = 5 * 1024 * 1024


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


def collect_payload(cfg: dict) -> dict:
    """設計 §4 の判定方法で issue 一覧ペイロードを組み立てる。"""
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

    state_items: dict = {}
    if not os.path.isfile(state_path):
        warnings.append("state.json がありません。全件「未要約」として表示しています。")
    else:
        try:
            with open(state_path, encoding="utf-8") as f:
                state = json.load(f)
            if isinstance(state.get("items"), dict):
                state_items = state["items"]
            else:
                warnings.append("state.json の形式が想定と違います。全件「未要約」として表示しています。")
        except (OSError, json.JSONDecodeError) as e:
            warnings.append(f"state.json を読めませんでした（{e}）。全件「未要約」として表示しています。")

    artifact_nums: set[int] = set()
    if os.path.isdir(runs_dir):
        for name in os.listdir(runs_dir):
            if name.isdigit() and os.path.isdir(os.path.join(runs_dir, name)):
                artifact_nums.add(int(name))

    state_nums = {int(k) for k in state_items if str(k).isdigit()}
    numbers = sorted(discovered | state_nums | artifact_nums)

    total_credits = 0.0
    if os.path.isfile(log_path):
        try:
            with open(log_path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        total_credits += float(json.loads(line).get("credits", 0.0))
                    except (json.JSONDecodeError, TypeError, ValueError):
                        continue
        except OSError as e:
            warnings.append(f"run-log.jsonl を読めませんでした: {e}")

    issues = []
    for num in numbers:
        rec = state_items.get(str(num)) or {}
        raw_status = rec.get("status") if isinstance(rec, dict) else None
        if raw_status == "done":
            status = "done"
        elif raw_status == "failed":
            status = "failed"
        else:
            status = "pending"
        stage = STAGE_LABELS.get(raw_status) if status == "pending" else None
        workdir = os.path.join(runs_dir, str(num))
        title = _read_title([
            os.path.join(workdir, "input_issue.md"),
            os.path.join(input_base, "issues", f"issue_{num}.md"),
        ])
        credits = rec.get("credits_total") if isinstance(rec, dict) else None
        issues.append({
            "number": num,
            "title": title,
            "status": status,
            "status_label": STATUS_LABELS[status],
            "raw_status": raw_status,
            "stage": stage,
            "fetched": num in discovered,
            "verdict": rec.get("verdict") if isinstance(rec, dict) else None,
            "credits": credits if isinstance(credits, (int, float)) else None,
            "failure_reason": _failure_reason(rec) if status == "failed" else None,
            "artifacts": {
                name: os.path.isfile(os.path.join(workdir, name))
                for name in ARTIFACT_NAMES
            },
        })

    fetch = cfg.get("fetch") or {}
    return {
        "target": {
            "owner": fetch.get("owner"),
            "repo": fetch.get("repo"),
            "milestone": fetch.get("milestone"),
        },
        "total_credits": round(total_credits, 4),
        "budget_warn_credits": cfg.get("budget_warn_credits"),
        "budget_stop_credits": cfg.get("budget_stop_credits"),
        "warnings": warnings,
        "issues": issues,
    }


INDEX_HTML = """<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>issue 要約状況</title>
<style>
body { font-family: sans-serif; margin: 1.5em; color: #222; }
header p { margin: 0.2em 0; color: #555; }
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
.sub { color: #666; font-size: 0.85em; }
.warning { background: #fff3cd; border: 1px solid #e0c36a; padding: 0.6em 1em;
           margin-top: 1em; }
.note { color: #666; font-size: 0.85em; margin-top: 1em; }
.artifacts button { margin: 0 0.3em 0.2em 0; padding: 0.1em 0.5em;
                    font-size: 0.85em; cursor: pointer; }
.artifacts button.active { font-weight: bold; }
#viewer { margin-top: 1.5em; border: 1px solid #bbb; }
#viewer[hidden] { display: none; }
#viewer-head { background: #f3f3f3; padding: 0.4em 0.8em;
               display: flex; justify-content: space-between; align-items: center; }
#viewer-body { margin: 0; padding: 0.8em; max-height: 70vh; overflow: auto;
               white-space: pre-wrap; word-break: break-word;
               font-family: monospace; font-size: 0.9em; }
#viewer-body.error { color: #c62828; }
</style>
</head>
<body>
<header>
<h1>issue 要約状況</h1>
<p id="target"></p>
<p id="credits"></p>
</header>
<div class="filters" id="filters">
<button data-filter="all" class="active">すべて</button>
<button data-filter="pending">未要約</button>
<button data-filter="failed">失敗</button>
<button data-filter="done">完了</button>
<button id="reload">更新</button>
</div>
<div id="warnings"></div>
<table>
<thead><tr><th>番号</th><th>タイトル</th><th>状態</th><th>verdict</th>
<th>消費 credits</th><th>成果物</th></tr></thead>
<tbody id="rows"></tbody>
</table>
<section id="viewer" hidden>
<div id="viewer-head"><strong id="viewer-title"></strong>
<button id="viewer-close">閉じる</button></div>
<pre id="viewer-body"></pre>
</section>
<p class="note">注：ターミナルから直接ハーネスを起動した場合の「実行中」は
この画面では検出できません。</p>
<script>
"use strict";
let allIssues = [];
let currentFilter = "all";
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
    if (currentFilter !== "all" && issue.status !== currentFilter) continue;
    const tr = document.createElement("tr");
    let sub = "";
    if (issue.stage) sub = '<div class="sub">' + esc(issue.stage) + "</div>";
    else if (issue.status === "pending")
      sub = '<div class="sub">' + (issue.fetched ? "取得済み" : "未取得") + "</div>";
    if (issue.failure_reason)
      sub += '<div class="sub">' + esc(issue.failure_reason) + "</div>";
    tr.innerHTML =
      "<td>#" + issue.number + "</td>" +
      "<td>" + esc(issue.title || "") + "</td>" +
      '<td><span class="badge ' + issue.status + '">' +
        esc(issue.status_label) + "</span>" + sub + "</td>" +
      "<td>" + esc(issue.verdict || "") + "</td>" +
      "<td>" + (issue.credits == null ? "" : issue.credits.toFixed(2)) + "</td>";
    const td = document.createElement("td");
    td.className = "artifacts";
    const arts = issue.artifacts || {};
    for (const name of ARTIFACT_ORDER) {
      if (!arts[name]) continue;
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = name;
      b.dataset.number = String(issue.number);
      b.dataset.name = name;
      if (viewing && viewing.number === issue.number && viewing.name === name)
        b.classList.add("active");
      td.appendChild(b);
    }
    tr.appendChild(td);
    rows.appendChild(tr);
  }
}
const ARTIFACT_ORDER = ["final.md", "translated.md", "review.json",
                        "plan.md", "draft.md"];
let viewing = null;
let viewSeq = 0;
async function showArtifact(number, name) {
  const seq = ++viewSeq;
  viewing = {number: number, name: name};
  render();
  const viewer = document.getElementById("viewer");
  const body = document.getElementById("viewer-body");
  document.getElementById("viewer-title").textContent = "#" + number + " " + name;
  body.className = "";
  body.textContent = "読み込み中…";
  viewer.hidden = false;
  let text, ok = false;
  try {
    const res = await fetch("/api/issues/" + encodeURIComponent(number) +
                            "/artifact?name=" + encodeURIComponent(name));
    if (res.ok) {
      text = await res.text();
      ok = true;
    } else {
      let msg = "HTTP " + res.status;
      try { msg += ": " + ((await res.json()).error || ""); } catch (e) {}
      text = "取得できませんでした（" + msg + "）";
    }
  } catch (e) {
    text = "取得できませんでした（" + e + "）";
  }
  if (seq !== viewSeq) return;  // 後から押した別の成果物を優先する
  body.className = ok ? "" : "error";
  // 生テキスト表示（設計 §10）。textContent 代入なので HTML として解釈されない
  body.textContent = text;
  viewer.scrollIntoView({block: "nearest"});
}
document.getElementById("rows").addEventListener("click", function (e) {
  const b = e.target.closest("button[data-name]");
  if (!b) return;
  showArtifact(Number(b.dataset.number), b.dataset.name);
});
document.getElementById("viewer-close").addEventListener("click", function () {
  viewSeq++;
  viewing = null;
  document.getElementById("viewer").hidden = true;
  document.getElementById("viewer-body").textContent = "";
  render();
});
async function load() {
  const res = await fetch("/api/issues");
  const data = await res.json();
  const t = data.target || {};
  document.getElementById("target").textContent =
    "対象: " + [t.owner, t.repo, t.milestone].filter(Boolean).join(" / ");
  document.getElementById("credits").textContent =
    "累積 credits: " + data.total_credits.toFixed(2) +
    "（warn " + data.budget_warn_credits +
    " / stop " + data.budget_stop_credits + "）";
  const w = document.getElementById("warnings");
  w.innerHTML = "";
  for (const msg of data.warnings || []) {
    const div = document.createElement("div");
    div.className = "warning";
    div.textContent = msg;
    w.appendChild(div);
  }
  allIssues = data.issues || [];
  render();
}
document.getElementById("filters").addEventListener("click", function (e) {
  const f = e.target.dataset && e.target.dataset.filter;
  if (!f) return;
  currentFilter = f;
  for (const b of document.querySelectorAll("#filters button[data-filter]"))
    b.classList.toggle("active", b.dataset.filter === f);
  render();
});
document.getElementById("reload").addEventListener("click", load);
load();
</script>
</body>
</html>
"""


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
            self._send(200, INDEX_HTML.encode("utf-8"),
                       "text/html; charset=utf-8")
            return
        if parsed.path == "/api/issues":
            params = parse_qs(parsed.query)
            status_filter = (params.get("status") or [None])[0]
            if status_filter is not None and status_filter not in STATUS_LABELS:
                self._send_json(400, {
                    "error": "status は done / failed / pending のいずれかです"})
                return
            try:
                payload = collect_payload(H.load_config())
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
        self._send_json(404, {"error": "not found"})

    def _get_artifact(self, number: int, query: str) -> None:
        names = parse_qs(query, keep_blank_values=True).get("name") or []
        if len(names) != 1:
            self._send_json(400, {"error": "name を1つ指定してください"})
            return
        try:
            text = read_artifact(H.load_config(), number, names[0])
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

    def _method_not_allowed(self) -> None:
        if not self._host_allowed():
            self._send_json(403, {"error": "Host ヘッダが許可されていません"})
            return
        self._send_json(405, {
            "error": "現在は読み取り専用です（実行指示はステップ3）"})

    do_POST = _method_not_allowed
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="issue 要約状況 Web UI（読み取り専用）")
    parser.add_argument("--port", type=int, default=None,
                        help="ポート番号（config.json の webui_port を上書き）")
    args = parser.parse_args(argv)
    if args.port is not None and not (1 <= args.port <= 65535):
        parser.error("--port は 1〜65535 で指定してください")
    cfg = H.load_config()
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
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
