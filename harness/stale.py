"""完了済み issue の更新チェック（#43。標準ライブラリのみ）。

GitHub 側の最終更新日時（issue の updated_at。UTC）と、手元で要約に使った
入力の取得時点を比べ、GitHub 側が新しい完了済み件を「更新あり」とする。
結果は保存先（runs フォルダ）直下の stale.json に保存し、Web UI は
これを読むだけで GitHub API を呼ばない。

手元の取得時点の基準（優先順）:
1. 成果物フォルダの input_meta.json の updated_at
   （取得時に GitHub が返した updated_at を記録したもの。#43 以降の取得・
   実行分に付く）。同じ GitHub の時計どうしの比較なので、手元の時計の
   ずれ・ファイルのコピーや git チェックアウトによる mtime の変化に
   左右されない。
2. 無ければ成果物フォルダの input_issue.md の更新時刻（mtime）。
   既存の成果物（input_meta.json が無いもの）向けの後方互換の基準。

時刻はすべて timezone 付きの UTC に変換してから比べる（mtime は
エポック秒なので UTC に直接変換でき、ローカルのタイムゾーンに依存しない）。
判定は「GitHub 側 ＞ 手元」の厳密な大小で、同時刻は更新なしとする。

stale.json の形式（version 1）:
    {
      "version": 1,
      "checked_at": "2026-12-27T10:00:00+00:00",   # チェック日時（UTC）
      "target": {"owner": ..., "repo": ..., "milestone": ...},
      "remote_count": 42,          # GitHub 一覧で得た件数
      "checked_done": 30,          # 判定した完了済み件数
      "stale": {
        "5158": {"remote_updated_at": "2026-12-20T01:02:03Z",
                 "local_basis": "input_meta" | "mtime",
                 "local_at": "2026-12-01T00:00:00+00:00"}
      }
    }
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone

STALE_NAME = "stale.json"
INPUT_META_NAME = "input_meta.json"
STALE_VERSION = 1


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_time(value) -> datetime | None:
    """ISO 8601 文字列（GitHub の "...Z" 形式を含む）を UTC の aware datetime に。

    タイムゾーン表記の無い文字列は UTC とみなす（GitHub API は常に UTC）。
    解釈できなければ None。
    """
    if not isinstance(value, str) or not value.strip():
        return None
    s = value.strip()
    if s.endswith(("Z", "z")):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def mtime_utc(path: str) -> datetime | None:
    """ファイルの更新時刻を UTC の aware datetime で返す（無ければ None）。"""
    try:
        return datetime.fromtimestamp(os.path.getmtime(path), tz=timezone.utc)
    except (OSError, ValueError, OverflowError):
        return None


def read_input_meta(workdir: str) -> dict | None:
    path = os.path.join(workdir, INPUT_META_NAME)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def local_basis(workdir: str) -> tuple[datetime, str] | None:
    """手元の取得時点の基準 (UTC の時刻, 種別)。基準が無ければ None。"""
    meta = read_input_meta(workdir)
    if meta is not None:
        at = parse_time(meta.get("updated_at"))
        if at is not None:
            return at, "input_meta"
    at = mtime_utc(os.path.join(workdir, "input_issue.md"))
    if at is not None:
        return at, "mtime"
    return None


def is_newer(remote_updated_at, local_at: datetime | None) -> bool:
    """GitHub 側 updated_at が手元の基準より厳密に新しければ True。"""
    remote = parse_time(remote_updated_at)
    if remote is None or local_at is None:
        return False
    return remote > local_at


def compute_stale(runs_dir: str, state_items: dict,
                  remote_updated: dict, target: dict | None = None,
                  artifact_done=()) -> dict:
    """完了済み（done）件について更新ありを判定し、stale.json の内容を返す。

    remote_updated は {issue番号(int|str): updated_at 文字列}。GitHub 一覧に
    無い完了済み件（マイルストーンから外れた等）は判定しない。
    artifact_done は、state.json に done の記録は無いが成果物（final.md）から
    完了と判定した件の番号（#47）。これも完了済みとして判定対象に含める。
    """
    remote = {str(k): v for k, v in remote_updated.items()}
    stale: dict = {}
    checked = 0
    done_keys = [str(k) for k, rec in (state_items or {}).items()
                 if isinstance(rec, dict) and rec.get("status") == "done"]
    done_keys += [str(n) for n in artifact_done if str(n) not in done_keys]
    for key in done_keys:
        if str(key) not in remote:
            continue
        basis = local_basis(os.path.join(runs_dir, str(key)))
        if basis is None:
            continue
        checked += 1
        local_at, kind = basis
        if is_newer(remote[str(key)], local_at):
            stale[str(key)] = {
                "remote_updated_at": remote[str(key)],
                "local_basis": kind,
                "local_at": local_at.isoformat(timespec="seconds"),
            }
    return {
        "version": STALE_VERSION,
        "checked_at": now_iso(),
        "target": target or {},
        "remote_count": len(remote),
        "checked_done": checked,
        "stale": dict(sorted(stale.items(), key=lambda kv: int(kv[0])
                             if kv[0].isdigit() else 0)),
    }


def stale_path(runs_dir: str) -> str:
    return os.path.join(runs_dir, STALE_NAME)


def save_stale(runs_dir: str, data: dict) -> None:
    """stale.json を原子的に書く（一時ファイル → os.replace）。"""
    path = stale_path(runs_dir)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def load_stale(runs_dir: str) -> tuple[dict | None, str | None]:
    """stale.json を読む。(内容, 警告)。

    ファイルが無ければ (None, None)。壊れている・形式違いなら
    (None, 警告文)。呼び出し側は「更新なし」として扱う。
    """
    path = stale_path(runs_dir)
    if not os.path.isfile(path):
        return None, None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as e:
        return None, f"stale.json を読めませんでした（{e}）。更新ありの表示は省略しています。"
    if not (isinstance(data, dict) and isinstance(data.get("stale"), dict)):
        return None, "stale.json の形式が想定と違います。更新ありの表示は省略しています。"
    return data, None


def clear_stale(runs_dir: str, numbers) -> bool:
    """stale.json から指定番号を取り除く（再取得して入力を更新した件）。

    ファイルが無い・壊れている場合は何もしない。変更したら True。
    """
    data, _warn = load_stale(runs_dir)
    if data is None:
        return False
    keys = {str(n) for n in numbers}
    if not keys & set(data["stale"]):
        return False
    data["stale"] = {k: v for k, v in data["stale"].items() if k not in keys}
    save_stale(runs_dir, data)
    return True


def write_input_meta(workdir: str, meta: dict) -> None:
    """成果物フォルダに input_meta.json（取得時の updated_at 等）を書く。"""
    path = os.path.join(workdir, INPUT_META_NAME)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
        f.write("\n")
