"""追加質問（#59）の文脈に入れる「関連PR・コミット情報」の探索（#61）。

追加質問の AI は文脈しか読めず GitHub を直接参照できないため、ハーネス側が
GitHub API（github_client.GitHubClient）で探索し、結果を文脈用のテキストにする。

探索の順序：
1. issue 本体（タイトル・作成日・クローズ日。認証・存在の確認を兼ねる）
2. タイムライン（GET /repos/{owner}/{repo}/issues/{n}/timeline）から、相互参照
   された PR、closed／referenced イベントのコミット参照、相互参照された通常
   issue を拾う
3. 同じリポジトリの PR は PR 本体（マージ先・マージコミット）とコミット一覧を
   取り、各コミットの変更ファイルを取得する（件数に上限あり）。タイムラインの
   コミット参照も1件ずつ詳細を取る
4. タイムラインで PR・コミットが見つからなければ、コミット検索
   （GET /search/commits）にフォールバックする。検索語は issue 番号と、
   成果物（final.md／translated.md）と issue タイトルから取った主要クラス名。
   結果は「候補であり確定ではない」と明記する
5. どれも無ければ status "none"（見つからない旨を明記）

結果の status："found"（タイムラインで確定）／"candidates"（検索の候補）／
"none"（見つからない）／"error"（issue 本体が取得できない＝認証・通信・権限等）。
エラーは例外にせず結果に入れて返す（質問は関連情報なしで続行できる）。
GitHub の呼び出しは短いタイムアウトで、レート制限時も待たない。
"""
from __future__ import annotations

import re
import threading
import time
from datetime import datetime, timedelta, timezone

import github_client

# ---- 上限（API 呼び出し回数と文脈の大きさを抑える）
MAX_PRS = 5                    # コミットまで取る PR の数（同じリポジトリの PR）
MAX_COMMITS_PER_PR = 30        # PR ごとに載せるコミット数
MAX_COMMIT_DETAILS = 20        # 変更ファイルを取りに行くコミット数（全体）
MAX_FILES_PER_COMMIT = 30      # コミットごとに載せる変更ファイル数
MAX_TIMELINE_COMMITS = 10      # タイムラインのコミット参照で詳細を取る数
MAX_LISTED_ISSUES = 10         # 相互参照 issue を載せる数
MAX_CLASS_TERMS = 2            # 検索語にするクラス名の数
SEARCH_PER_QUERY = 5           # 検索語ごとの取得件数
MAX_CANDIDATES = 10            # 候補として載せるコミット数
MAX_CANDIDATE_DETAILS = 5      # 候補のうち変更ファイルを取りに行く数
MESSAGE_MAX_CHARS = 600        # コミットメッセージ1件の上限
NEAR_DAYS = 30                 # issue 期間（作成〜クローズ＋この日数）内かの目安
HTTP_TIMEOUT_SEC = 20
CACHE_TTL_SEC = 600            # 概算と送信で同じ探索結果を使い回す時間

OWNER_REPO_RE = re.compile(r"[A-Za-z0-9_.-]{1,100}", re.ASCII)
_CLASS_RE = re.compile(r"(?<![A-Za-z0-9_$])([A-Z][A-Za-z0-9]{5,79})(?![A-Za-z0-9_])")
_CLASS_STOP = {
    "GitHub", "JavaScript", "TypeScript", "PostgreSQL", "MySQL", "MongoDB",
    "OpenJDK", "IntelliJ", "GraalVM", "MariaDB", "SQLServer", "HyperSQL",
    "GitLab", "YouTube", "LinkedIn", "WebUI", "README", "JUnit",
}

_CACHE: dict[tuple, tuple[float, dict]] = {}
_CACHE_LOCK = threading.Lock()


def class_terms(texts: list[tuple[str, int]], repo: str = "",
                limit: int = MAX_CLASS_TERMS) -> list[str]:
    """[(本文, 重み)] から主要クラス名らしい語を出現数（重み付き）順に返す。

    UpperCamelCase（大文字2つ以上・小文字を含む・6文字以上）の語を数える。
    リポジトリ名と同じ語、一般的な製品名は除く。同数なら先に出た語を優先。
    """
    score: dict[str, int] = {}
    order: dict[str, int] = {}
    repo_key = re.sub(r"[^a-z0-9]", "", repo.lower())
    for text, weight in texts:
        for m in _CLASS_RE.finditer(text or ""):
            w = m.group(1)
            if sum(1 for c in w if c.isupper()) < 2 or not any(c.islower() for c in w):
                continue
            if w in _CLASS_STOP or w.lower() == repo_key:
                continue
            score[w] = score.get(w, 0) + weight
            order.setdefault(w, len(order))
    ranked = sorted(score, key=lambda w: (-score[w], order[w]))
    return ranked[:limit]


def _first_line(msg: str) -> str:
    return (msg or "").strip().split("\n", 1)[0]


def _clip(text: str, n: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= n else text[:n] + "…（以下省略）"


def _parse_ts(s) -> datetime | None:
    if not isinstance(s, str) or not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def _commit_info(raw: dict, with_files: bool) -> dict:
    c = raw.get("commit") or {}
    author = c.get("author") or {}
    committer = c.get("committer") or {}
    info = {"sha": raw.get("sha") or "", "url": raw.get("html_url") or "",
            "authored_at": author.get("date") or "",
            "committed_at": committer.get("date") or "",
            "message": c.get("message") or "", "files": None, "files_total": None}
    if with_files and isinstance(raw.get("files"), list):
        files = [f"{f.get('filename')}（{f.get('status')}）"
                 for f in raw["files"] if isinstance(f, dict) and f.get("filename")]
        info["files_total"] = len(files)
        info["files"] = files[:MAX_FILES_PER_COMMIT]
    return info


def _err(step: str, e: Exception) -> str:
    return f"{step}: {str(e)[:300]}"


def explore(owner: str, repo: str, number: int, artifact_texts: list[tuple[str, int]],
            client_factory=None) -> dict:
    """関連PR・コミット情報を探索して結果（dict）を返す。例外は送出しない。"""
    make = client_factory or (lambda o, r: github_client.GitHubClient(
        o, r, timeout=HTTP_TIMEOUT_SEC, rate_limit_wait=False))
    res = {"status": "none", "owner": owner, "repo": repo, "number": number,
           "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "issue": None, "prs": [], "other_prs": [], "commits": [], "issues": [],
           "candidates": [], "search_terms": [], "errors": [], "notes": []}
    client = make(owner, repo)
    details_left = MAX_COMMIT_DETAILS

    # 1. issue 本体（認証・存在の確認を兼ねる。失敗したら以降は呼ばない）
    try:
        raw = client.get_issue(number)
        res["issue"] = {"title": raw.get("title") or "", "state": raw.get("state") or "",
                        "created_at": raw.get("created_at") or "",
                        "closed_at": raw.get("closed_at") or ""}
    except Exception as e:
        res["status"] = "error"
        res["errors"].append(_err("issue の取得", e))
        return res

    # 2. タイムライン
    refs = {"prs": [], "commits": [], "issues": []}
    try:
        refs = client.find_related_refs(number)
    except Exception as e:
        res["errors"].append(_err("タイムラインの取得", e))
    res["issues"] = refs["issues"][:MAX_LISTED_ISSUES]
    if len(refs["issues"]) > MAX_LISTED_ISSUES:
        res["notes"].append(f"相互参照 issue は {len(refs['issues'])} 件中 "
                            f"{MAX_LISTED_ISSUES} 件だけ載せています")

    # 3. PR（同じリポジトリのものだけ詳細を取る。マージ済みを先に、新しい順）
    same = [p for p in refs["prs"] if p["same_repo"]]
    res["other_prs"] = [p for p in refs["prs"] if not p["same_repo"]][:MAX_LISTED_ISSUES]
    same.sort(key=lambda p: (bool(p.get("merged_at")), p.get("created_at") or ""),
              reverse=True)
    if len(same) > MAX_PRS:
        res["notes"].append(f"関連 PR は {len(same)} 件中 {MAX_PRS} 件だけ詳細を載せています")
    for p in same[:MAX_PRS]:
        pr = dict(p, base=None, merge_commit_sha=None, commits=[], commits_total=None)
        try:
            pull = client.get_pull(p["number"])
            pr.update(base=(pull.get("base") or {}).get("ref"),
                      merged_at=pull.get("merged_at"),
                      merge_commit_sha=pull.get("merge_commit_sha") if pull.get("merged_at") else None,
                      state=pull.get("state") or pr["state"],
                      title=pull.get("title") or pr["title"])
        except Exception as e:
            res["errors"].append(_err(f"PR #{p['number']} の取得", e))
        try:
            items = client.list_pr_commits(p["number"])
            pr["commits_total"] = len(items)
            for it in items[:MAX_COMMITS_PER_PR]:
                info = _commit_info(it, with_files=False)
                if details_left > 0:
                    details_left -= 1
                    try:
                        info = _commit_info(client.get_commit(info["sha"]), with_files=True)
                    except Exception as e:
                        res["errors"].append(_err(f"コミット {info['sha'][:10]} の取得", e))
                pr["commits"].append(info)
        except Exception as e:
            res["errors"].append(_err(f"PR #{p['number']} のコミット一覧の取得", e))
        res["prs"].append(pr)

    # タイムラインのコミット参照
    for cref in refs["commits"][:MAX_TIMELINE_COMMITS]:
        info = {"sha": cref["sha"], "url": "", "authored_at": "", "committed_at": "",
                "message": "", "files": None, "files_total": None}
        try:
            info = _commit_info(client.get_commit(cref["sha"], cref.get("commit_url")),
                                with_files=True)
        except Exception as e:
            res["errors"].append(_err(f"コミット {cref['sha'][:10]} の取得", e))
        info.update(event=cref["event"], event_at=cref["created_at"])
        res["commits"].append(info)

    if res["prs"] or res["commits"]:
        res["status"] = "found"
        return res

    # 4. コミット検索へのフォールバック
    terms = [str(number)] + class_terms(
        artifact_texts + [((res["issue"] or {}).get("title", ""), 3)], repo)
    res["search_terms"] = terms
    found: dict[str, dict] = {}
    for term in terms:
        q = f"repo:{owner}/{repo} {term}"
        try:
            data = client.search_commits(q, per_page=SEARCH_PER_QUERY)
        except Exception as e:
            res["errors"].append(_err(f"コミット検索「{q}」", e))
            continue
        for it in (data.get("items") or [])[:SEARCH_PER_QUERY]:
            sha = it.get("sha")
            if not sha:
                continue
            if sha in found:
                found[sha]["matched"].append(term)
                continue
            info = _commit_info(it, with_files=False)
            info["matched"] = [term]
            found[sha] = info
    cands = list(found.values())
    # 両方の語に当たったもの → 新しいもの の順
    cands.sort(key=lambda c: (len(c["matched"]), c["committed_at"]), reverse=True)
    if len(cands) > MAX_CANDIDATES:
        res["notes"].append(f"検索の候補は {len(cands)} 件中 {MAX_CANDIDATES} 件だけ載せています")
    cands = cands[:MAX_CANDIDATES]
    created = _parse_ts((res["issue"] or {}).get("created_at"))
    closed = _parse_ts((res["issue"] or {}).get("closed_at")) or datetime.now(timezone.utc)
    for i, c in enumerate(cands):
        t = _parse_ts(c["committed_at"]) or _parse_ts(c["authored_at"])
        c["near_issue"] = bool(created and t and
                               created - timedelta(days=NEAR_DAYS) <= t
                               <= closed + timedelta(days=NEAR_DAYS))
        if i < MAX_CANDIDATE_DETAILS:
            try:
                full = _commit_info(client.get_commit(c["sha"]), with_files=True)
                c["files"], c["files_total"] = full["files"], full["files_total"]
            except Exception as e:
                res["errors"].append(_err(f"コミット {c['sha'][:10]} の取得", e))
    res["candidates"] = cands
    timeline_failed = any(e.startswith("タイムラインの取得") for e in res["errors"])
    search_failed = sum(1 for e in res["errors"] if e.startswith("コミット検索"))
    if cands:
        res["status"] = "candidates"
    elif timeline_failed or search_failed == len(terms):
        # 「見つからない」と言い切れるだけの確認ができなかった
        res["status"] = "error"
    else:
        res["status"] = "none"
    return res


# ---------------------------------------------------------------- 文脈テキスト
def _commit_lines(c: dict, indent: str = "") -> list[str]:
    sha = c.get("sha") or ""
    when = c.get("committed_at") or c.get("authored_at") or "日時不明"
    head = f"{indent}- コミット {sha[:12]}（{when}）"
    if c.get("url"):
        head += f" {c['url']}"
    out = [head]
    msg = _clip(c.get("message") or "", MESSAGE_MAX_CHARS)
    if msg:
        out += [f"{indent}  メッセージ："] + [f"{indent}    {ln}" for ln in msg.split("\n")]
    else:
        out.append(f"{indent}  メッセージ：（取得できませんでした）")
    if c.get("files") is not None:
        more = (f" ほか {c['files_total'] - len(c['files'])} 件"
                if c["files_total"] and c["files_total"] > len(c["files"]) else "")
        out.append(f"{indent}  変更ファイル：" + ("、".join(c["files"]) or "なし") + more)
    else:
        out.append(f"{indent}  変更ファイル：（未取得。件数上限のため）")
    return out


def summary(res: dict) -> str:
    """qa.md・画面用の1行の要約。"""
    st = res["status"]
    if st == "found":
        bits = []
        if res["prs"]:
            bits.append("PR " + "、".join(
                f"#{p['number']}" + ("（マージ済み）" if p.get("merged_at") else f"（{p.get('state') or '状態不明'}）")
                for p in res["prs"]))
        if res["commits"]:
            bits.append("コミット " + "、".join(c["sha"][:10] for c in res["commits"]))
        s = "タイムラインから " + "・".join(bits)
    elif st == "candidates":
        s = (f"コミット検索の候補 {len(res['candidates'])} 件（確定ではない。検索語："
             + "、".join(res["search_terms"]) + "）")
    elif st == "none":
        s = "見つかりませんでした（タイムライン・コミット検索とも該当なし"
        if res["search_terms"]:
            s += "。検索語：" + "、".join(res["search_terms"])
        s += "）"
    else:
        s = "取得できませんでした（" + (res["errors"][0] if res["errors"] else "不明なエラー") + "）"
    if res["issues"]:
        s += "。相互参照 issue " + "、".join(f"#{i['number']}" for i in res["issues"])
    if res["errors"] and st != "error":
        s += f"。一部取得できず（{len(res['errors'])} 件）"
    return s


def context_text(res: dict) -> str:
    """文脈に入れる本文（Markdown 風のプレーンテキスト）。"""
    o, r, n = res["owner"], res["repo"], res["number"]
    lines = [f"取得元：GitHub API（{o}/{r} issue #{n}。ハーネスが {res['fetched_at']} に取得）"]
    iss = res.get("issue")
    if iss:
        lines.append(f"issue：{iss['title']}（状態 {iss['state']}、作成 {iss['created_at'] or '不明'}、"
                     f"クローズ {iss['closed_at'] or 'なし'}）")
    lines.append("")
    st = res["status"]
    if st == "found":
        lines.append("## issue のタイムラインに記録された関連 PR・コミット（GitHub 上の記録）")
        for p in res["prs"]:
            state = "マージ済み " + p["merged_at"] if p.get("merged_at") else (p.get("state") or "状態不明")
            lines.append("")
            lines.append(f"### PR #{p['number']}：{p['title']}（{state}"
                         + (f"、マージ先 {p['base']}" if p.get("base") else "") + "）")
            if p.get("url"):
                lines.append(p["url"])
            if p.get("merge_commit_sha"):
                lines.append(f"マージコミット：{p['merge_commit_sha'][:12]}")
            if p.get("commits_total") is None:
                lines.append("コミット一覧：（取得できませんでした）")
            else:
                more = (f"（全 {p['commits_total']} 件中 {len(p['commits'])} 件）"
                        if p["commits_total"] > len(p["commits"]) else f"（{p['commits_total']} 件）")
                lines.append("コミット一覧" + more + "：")
                for c in p["commits"]:
                    lines += _commit_lines(c)
        if res["commits"]:
            lines += ["", "### タイムラインのコミット参照（closed＝このコミットで issue がクローズ、"
                          "referenced＝コミットメッセージ等から参照）"]
            for c in res["commits"]:
                lines.append(f"- イベント {c.get('event')}（{c.get('event_at') or '日時不明'}）")
                lines += _commit_lines(c, "  ")
    elif st == "candidates":
        lines += [
            "## コミット検索の候補（確定ではありません）",
            "issue のタイムラインに PR・コミットの記録が無かったため、コミット検索 API"
            "（GET /search/commits）で拾った候補です。issue と無関係のコミットが含まれ得ます。"
            "関連を断定する根拠にはなりません。",
            "検索語：" + "、".join(f"「repo:{o}/{r} {t}」" for t in res["search_terms"]),
        ]
        for c in res["candidates"]:
            lines.append("")
            near = "issue の期間内（作成〜クローズ後30日）" if c.get("near_issue") else "issue の期間外"
            lines.append(f"一致した検索語：{'、'.join(c['matched'])}／{near}")
            lines += _commit_lines(c)
    elif st == "none":
        lines += ["関連PR・コミット情報は見つかりませんでした。",
                  "（issue のタイムラインに PR・コミットの記録が無く、コミット検索"
                  + ("（検索語：" + "、".join(res["search_terms"]) + "）" if res["search_terms"] else "")
                  + "でも該当がありませんでした）"]
    else:
        lines += ["関連PR・コミット情報は取得できませんでした（GitHub API のエラー）。",
                  "理由：" + "／".join(res["errors"][:3])]
    if res["issues"]:
        lines += ["", "## 相互参照された issue（PR ではない通常の issue。修正内容そのものではない）"]
        for i in res["issues"]:
            lines.append(f"- {i['repo']}#{i['number']}：{i['title']}（{i['state']}、"
                         f"参照 {i['created_at'] or '日時不明'}） {i['url']}")
    if res["other_prs"]:
        lines += ["", "## 別リポジトリからの相互参照 PR（このリポジトリの修正ではない可能性が高い。詳細は未取得）"]
        for p in res["other_prs"]:
            lines.append(f"- {p['repo']}#{p['number']}：{p['title']}（{p['state']}） {p['url']}")
    if res["notes"]:
        lines += [""] + [f"注：{x}" for x in res["notes"]]
    if res["errors"] and st != "error":
        lines += ["", "注：一部の情報は取得できませんでした：" + "／".join(res["errors"][:5])]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- キャッシュ
def get_related(owner: str, repo: str, number: int,
                artifact_texts: list[tuple[str, int]], *, use_cache: bool = True) -> dict:
    """探索結果（text・summary・cached を足したもの）。エラー以外は CACHE_TTL_SEC 秒
    キャッシュする（概算 API と質問送信で同じ結果を使い、GitHub への問い合わせを減らす）。"""
    terms = tuple(class_terms(artifact_texts, repo))
    key = (owner.lower(), repo.lower(), number, terms)
    now = time.monotonic()
    if use_cache:
        with _CACHE_LOCK:
            hit = _CACHE.get(key)
            if hit and now - hit[0] <= CACHE_TTL_SEC:
                return {**hit[1], "cached": True}
    res = explore(owner, repo, number, artifact_texts)
    res["text"] = context_text(res)
    res["summary"] = summary(res)
    if res["status"] != "error":
        with _CACHE_LOCK:
            for k in [k for k, v in _CACHE.items() if now - v[0] > CACHE_TTL_SEC]:
                del _CACHE[k]
            _CACHE[key] = (now, res)
    return {**res, "cached": False}


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()
