"""対象（GitHub リポジトリ＋milestone）の解決（#49）。

config.json の `targets` 配列で複数の対象を設定できる。各要素は
  name（省略可）, owner, repo, milestone, state, exclude_issues（省略可）
`targets` が無い／空の場合は、従来どおり `fetch` の owner/repo/milestone/state
を1件の対象として扱う（後方互換）。

対象の解決はこのモジュールの関数だけで行い、harness / fetcher / webui で
共有する。解決結果は「実効 config」（config を複製し、fetch の
owner/repo/milestone/state と exclude_issues を対象の値に差し替えたもの）
として返すので、下流の処理（保存先・取得・リンク化等）は従来どおり
cfg["fetch"] と cfg["exclude_issues"] を読むだけでよい。
"""
from __future__ import annotations

import copy

TARGET_FIELDS = ("owner", "repo", "milestone", "state")
NAME_MAX_LEN = 100


class TargetError(ValueError):
    """targets の設定不備、または存在しない対象の指定。"""


def default_name(owner, repo, milestone) -> str:
    """name 省略時の表示名 owner/repo@milestone。"""
    base = f"{owner or '?'}/{repo or '?'}"
    return f"{base}@{milestone}" if milestone else base


def _check_exclude(value, where: str) -> list[int]:
    if not isinstance(value, list) or any(
            type(n) is not int or n <= 0 for n in value):
        raise TargetError(f"{where} の exclude_issues は issue 番号（正の整数）の"
                          "配列で指定してください")
    return list(value)


def _check_name(name, where: str) -> str:
    if not isinstance(name, str) or not name.strip():
        raise TargetError(f"{where} の name は空でない文字列で指定してください"
                          "（省略すると owner/repo@milestone になります）")
    name = name.strip()
    if len(name) > NAME_MAX_LEN:
        raise TargetError(f"{where} の name が長すぎます（{NAME_MAX_LEN} 文字まで）")
    if any(ord(c) < 0x20 or ord(c) == 0x7f for c in name):
        raise TargetError(f"{where} の name に制御文字が含まれています")
    return name


def list_targets(cfg: dict) -> list[dict]:
    """設定から対象の一覧を作る（検証込み。不備は TargetError）。

    戻り値の各要素: {"name", "owner", "repo", "milestone", "state",
    "exclude_issues"（上書きが無ければ None）, "legacy"（fetch 由来なら True）}
    """
    raw = cfg.get("targets")
    if raw is None or raw == []:
        fetch = cfg.get("fetch") or {}
        if not isinstance(fetch, dict):
            raise TargetError("config.json の fetch はオブジェクトで指定してください")
        return [{
            "name": default_name(fetch.get("owner"), fetch.get("repo"),
                                 fetch.get("milestone")),
            **{k: fetch.get(k) for k in TARGET_FIELDS},
            "exclude_issues": None,
            "legacy": True,
        }]
    if not isinstance(raw, list):
        raise TargetError("config.json の targets は配列で指定してください")
    out: list[dict] = []
    seen_names: dict[str, int] = {}
    seen_dirs: dict[tuple, int] = {}
    for i, t in enumerate(raw, 1):
        where = f"config.json の targets の {i} 件目"
        if not isinstance(t, dict):
            raise TargetError(f"{where} はオブジェクトで指定してください")
        missing = [k for k in TARGET_FIELDS
                   if not (isinstance(t.get(k), str) and t.get(k).strip())]
        if missing:
            raise TargetError(f"{where} に必須項目がありません（または空）: "
                              + ", ".join(missing))
        vals = {k: t[k].strip() for k in TARGET_FIELDS}
        if "name" in t and t["name"] is not None:
            name = _check_name(t["name"], where)
        else:
            name = default_name(vals["owner"], vals["repo"], vals["milestone"])
        if name in seen_names:
            raise TargetError(f"{where} の name「{name}」が {seen_names[name]} 件目と"
                              "重複しています（name 省略時は owner/repo@milestone）")
        seen_names[name] = i
        # 成果物の保存先 outputs/run/{owner}/{repo}/{milestone}/ が同じだと
        # state.json・run-log.jsonl を共有してしまうので、重複は認めない
        key = (vals["owner"], vals["repo"], vals["milestone"])
        if key in seen_dirs:
            raise TargetError(f"{where} は {seen_dirs[key]} 件目と owner/repo/milestone"
                              "が同じです（成果物の保存先が衝突するため設定できません）")
        seen_dirs[key] = i
        exclude = None
        if t.get("exclude_issues") is not None:
            exclude = _check_exclude(t["exclude_issues"], where)
        out.append({"name": name, **vals, "exclude_issues": exclude,
                    "legacy": False})
    return out


def effective_config(cfg: dict, target: dict) -> dict:
    """対象ごとの実効 config を組み立てる（元の cfg は変更しない）。"""
    eff = copy.deepcopy(cfg)
    fetch = dict(eff.get("fetch") or {})
    for k in TARGET_FIELDS:
        fetch[k] = target.get(k)
    eff["fetch"] = fetch
    if target.get("exclude_issues") is not None:
        eff["exclude_issues"] = list(target["exclude_issues"])
    eff["target"] = {"name": target["name"],
                     **{k: target.get(k) for k in TARGET_FIELDS}}
    return eff


def resolve_target(cfg: dict, name: str | None = None) -> tuple[dict, dict]:
    """name の対象（None なら先頭）を (対象, 実効 config) で返す。

    設定不備・存在しない name は TargetError。
    """
    targets = list_targets(cfg)
    if name is None:
        target = targets[0]
    else:
        found = [t for t in targets if t["name"] == name]
        if not found:
            raise TargetError(f"対象「{name}」は設定にありません。設定済みの対象: "
                              + ", ".join(t["name"] for t in targets))
        target = found[0]
    return target, effective_config(cfg, target)


def public_info(target: dict) -> dict:
    """画面・API 向けの対象情報。"""
    return {"name": target["name"],
            **{k: target.get(k) for k in TARGET_FIELDS}}
