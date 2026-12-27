# 要約状況確認・実行指示 Web UI 設計案

- 作成：2026-12-27（設計のみ。実装は未着手）
- 実装状況（2026-12-27 追記）：ステップ1〜3（読み取り専用の一覧、成果物閲覧、実行制御）は `harness/webui.py` として実装・マージ済み。Windows 実機（一覧表示、成果物参照、未要約件の実行指示から要約完了まで）と Linux で動作確認済み。ステップ4は本ドキュメント整備（`docs/setup-guide.md`・README への起動手順と切り分けの追記）。次版の仕様調整として、一覧から元 issue へのリンク（#35）、成果物の別タブ表示＋コピーボタン（#31）、.md プレビュー＋PlantUML 図表示（#32）を実装済み。以下の設計本文は作成時点のまま
- 目的：issue 一覧と要約状況をブラウザで確認し、未要約の issue を選んで要約を実行できるようにする

## 1. 目的とスコープ

### v1 でやること

- issue 一覧の表示：番号、タイトル、要約状況（完了／失敗／未要約／実行中）、verdict、消費 credits
- 未要約・失敗の issue をチェックボックスで選択し、確認ダイアログを経て要約を実行
- 実行中の進捗表示（対象 issue、役割ごとの進行、累積 credits）
- 成果物の閲覧：`final.md`（要約）、`translated.md`（翻訳）、`review.json` の表示
- ローカル実行のみ。起動した本人のブラウザから使う

### v1 でやらないこと

- 公開サーバへの配置、複数人利用、認証付き運用
- config.json の編集（モデル、予算ガード、fetch 対象の変更は従来どおりファイル編集）
- 実行中のキャンセル（後述。v1 は完了待ちを基本とし、止める場合はターミナル側でプロセスを止める）
- 成果物の編集、GitHub への投稿・マージ等の書き込み操作
- 複数 milestone／複数リポジトリの同時表示（未決事項参照）

## 2. 全体構成

- 実体は `harness/webui.py` 1ファイル（案）。HTML／CSS／JavaScript は文字列として埋め込み、静的ファイルを持たない
- Python 標準ライブラリのみ（`http.server`）。依存ゼロ方針を維持する
- 起動：`python webui.py`（Linux は `python3`）。ポートは `harness/config.json` の `webui_port`（既定値 8765。キー未設定時は 8765）で指定し、`--port` で上書きできる。`127.0.0.1` にバインドし、起動時に URL を表示する
- ブラウザは表示と操作だけを担い、状態の正本は従来どおり `state.json` と成果物フォルダに置く。Web UI 専用の DB は作らない

```
ブラウザ ──HTTP(127.0.0.1)──> webui.py ──読み取り──> state.json / run-log.jsonl / 成果物
                                 │
                                 └──子プロセス起動──> harness.py --items <番号,...> [--reset-failed]
                                                            │
                                                            └──> Copilot CLI（5役割）
```

- 保存先（RUNS_DIR）の解決はハーネスと同一規則を使う：config の fetch に owner／repo／milestone が揃えば `outputs/run/{owner}/{repo}/{milestone}/`、無ければ `harness/runs/`
  - 解決ロジックは `harness.py` の `default_runs_dir` と `fetcher.effective_input_base` を import して再利用し、二重実装しない
  - import の副作用（モジュール読み込み時に実行が始まらないこと）は実装時に確認する
- 実行指示は既存 CLI の組み合わせで表す：選択番号を `--items` に渡し、失敗件を含む場合は `--reset-failed` を付ける。新しい実行経路は作らない
- 予算ガード（warn 300／stop 600 credits）はハーネス側で従来どおり効く。Web UI は上書きしない

## 3. 画面構成

### 一覧画面（単一ページ）

- ヘッダー：対象（owner／repo／milestone）、累積 credits（run-log 合計）、予算ガードの warn／stop 値、更新ボタン
- 一覧テーブル：チェックボックス、番号、タイトル、状態バッジ、途中段階（翻訳済み等）、verdict、消費 credits、成果物リンク
  - 状態バッジ：完了（緑）／失敗（赤）／未要約（灰）／実行中（青、点滅）
  - チェック可能：未要約と失敗のみ。完了と実行中は無効化
  - 「未要約・失敗をすべて選択」ボタンと、選択件数・概算 credits の常時表示
- タイトルは `input_issue.md` の先頭見出し（`# ...`）から取る。取得前でファイルが無い件は番号のみ表示

### 実行確認ダイアログ

- 選択件数と番号一覧、概算 credits（算出方法は §6）、失敗件を含む場合は再実行になる旨を表示
- 「実行する」を押すまで何も起動しない。credits 消費を伴う操作であることを明記

### 進捗表示

- 実行中は一覧上部に進捗バー領域を表示：現在の対象 issue、完了した役割、累積 credits、経過時間
- 3秒間隔でポーリングし、一覧のバッジも追随させる
- ハーネスの標準出力はログファイルに保存し、末尾を折りたたみ表示できるようにする（異常時の切り分け用）

### 成果物閲覧

- issue 行から `final.md`／`translated.md`／`review.json` をモーダルまたは別ペインで表示
- 表示方法（生テキストか Markdown レンダリングか）は未決事項。v1 推奨は生テキスト＋等幅表示（依存ゼロを保てるため）

## 4. 状態の判定方法

一覧の母集合は次の和集合とし、番号順に表示する。

- 取得済み入力（`discover_items`：入力フォルダの `issue_<番号>.md`、exclude 適用後）
- `state.json` の `items` に記録のある番号
- 成果物フォルダ（RUNS_DIR 直下の数字フォルダ）がある番号

状態は `state.json` の `items[<番号>].status` から導く。

| state の status | バッジ | 補足表示 |
|---|---|---|
| `done` | 完了 | verdict、credits_total |
| `failed` | 失敗 | failure の理由（あれば） |
| `pending`／記録なし | 未要約 | 取得済みか未取得か |
| `translated`／`planned`／`drafted`／`reviewed`／`fixed`／`verified` | 未要約 | 途中段階（翻訳済み／計画済み等） |
| Web UI が起動した実行の対象 | 実行中 | 現在の役割 |

- `state.json` が無い、または壊れている場合は全件「未要約」として表示し、画面に警告を出す（落とさない）
- 「実行中」は Web UI 自身が起動した子プロセスが生きている間だけ確実に判定できる
  - ターミナルから直接ハーネスを起動した場合の実行中は検出できない（v1 の制約として画面に明記）
  - 将来、RUNS_DIR にロックファイル（pid 記録）を置く規約をハーネスと共有すれば検出可能になる（§6）
- 役割ごとの進行は `state.json` の `roles` と run-log.jsonl の末尾から読む。どちらも役割完了ごとに即時記録されるため、ポーリングで追える

## 5. API 設計

すべて JSON。エラー時は `{"error": "..."}` と HTTP ステータスで返す。

| メソッド／パス | 用途 | 主なレスポンス |
|---|---|---|
| `GET /` | 一覧画面（HTML） | 埋め込み HTML |
| `GET /api/issues` | issue 一覧と状態 | 対象情報、累積 credits、issue 配列（番号、タイトル、状態、途中段階、verdict、credits、成果物の有無） |
| `GET /api/issues/<番号>/artifact?name=final.md` | 成果物取得 | プレーンテキスト（name は許可リスト方式） |
| `POST /api/run` | 実行開始 | 起動可否、対象番号、概算 credits。実行中なら 409 |
| `GET /api/run/status` | 実行状態 | 実行中か、対象番号、開始時刻、ログ末尾、終了コード（終了後） |

- `POST /api/run` のリクエスト：`{"items": [5518, 5519], "reset_failed": true}`
  - サーバ側でも再検証する：番号が母集合に含まれること、完了済みでないこと、件数上限（案：50件）
  - 失敗件が含まれる場合は `reset_failed` の有無によらず、ハーネス側の扱い（failed はスキップ）に注意。UI は失敗件選択時に自動で `--reset-failed` を付ける
- 成果物の `name` は `final.md`／`translated.md`／`plan.md`／`draft.md`／`review.json` の許可リストに限定し、パストラバーサルを防ぐ

## 6. 実行制御

- 二重起動防止：Web UI プロセス内に実行中フラグと子プロセス参照を持ち、実行中の `POST /api/run` は 409 で拒否する。実行ボタンも無効化する
  - Web UI を再起動すると実行中情報は失われる。子プロセスは Web UI と独立に走り続け、結果は state.json に残るため、再起動後は一覧の状態で結果を確認できる
  - ターミナルからの直接起動との競合は v1 では防げない。将来案として RUNS_DIR のロックファイル規約を検討する（ハーネス側の変更を伴うため v1 範囲外）
- 子プロセス起動：`[sys.executable, harness.py のパス, "--items", "5518,5519", ...]` を引数リストで渡し、シェルを介さない。作業フォルダは harness フォルダ。標準出力・標準エラーは RUNS_DIR の `webui-run.log` に追記する
  - 環境変数は親から引き継ぐ（`GITHUB_TOKEN` は取得に必要。Copilot CLI への継承除外はハーネス側で処理済み）
- ハーネス異常終了時：終了コードとログ末尾を画面に表示する。完了した件は state.json に残るため、一覧は部分完了として正しく表示される。再実行は失敗・未要約の再選択でよい
- 予算ガードとの関係：stop 到達時はハーネスが途中で止まり、残りは未要約のまま残る。UI はその旨をログと状態から表示する。概算が stop 残量を超える場合は確認ダイアログで警告する
- 概算 credits の出し方：完了済み issue の `credits_total` 平均（実績が無ければ 40）× 件数 ＋ 事前確認分 約7。あくまで目安として「概算」と明記する

## 7. セキュリティ

- バインドは `127.0.0.1` 固定。外部公開しない前提のため認証は付けないが、以下は入れる
  - Host ヘッダ検査：`127.0.0.1`／`localhost` 以外を拒否（DNS リバインディング対策）
  - POST には起動ごとに生成するランダムトークンを要求する（画面 HTML に埋め込み、`X-WebUI-Token` ヘッダで送る）。他サイトからのフォーム POST や fetch では付けられないため、CSRF 的な実行指示を防げる
- トークン類（`GITHUB_TOKEN` 等）を画面・API レスポンス・ログ表示に出さない
- 成果物取得は許可リスト方式（§5）。入力フォルダや config の任意ファイル読み取りは提供しない
- 実行指示は credits 消費を伴うため、確認ダイアログ必須（§3）。API 直叩きでも同じ検証を通す

## 8. Windows／Linux 両対応の注意

直近の Windows 検証で見つかった3不具合の教訓を反映する。

- 子プロセス起動は引数リスト方式とし、シェル文字列を組み立てない（cmd シムの引数破壊を避ける。プロンプトはハーネス側で stdin 渡しに修正済み）
- ハーネスの起動には `sys.executable` を使い、`python`／`python3` のコマンド名差異を持ち込まない
- ファイル読み書きは `encoding="utf-8"` を明示し、ログ表示では `errors="replace"` を使う（cp932 復号問題の再発防止）
- パス組み立ては `os.path.join` のみ。区切り文字の直書きをしない
- HTTP レスポンスの文字コードは UTF-8 を明示する（`Content-Type: ...; charset=utf-8`）
- ポート使用中エラー時は、別ポートを案内するメッセージを出して終了する（自動で空きポートを探すかは未決事項）

## 9. 実装ステップの分割案

各ステップで動作確認してから次へ進む。credits を消費するのはステップ3の実確認のみ。

1. **読み取り専用の一覧**：`webui.py` 新規作成、`GET /` と `GET /api/issues`、状態判定、バッジ表示
   - 確認：既存の実行結果（done／failed／pending 混在）で表示が state.json と一致すること。state.json が無い状態でも落ちないこと
2. **成果物閲覧**：artifact API と表示ペイン
   - 確認：final.md 等が表示できること。許可リスト外の name が拒否されること
3. **実行制御**：確認ダイアログ、`POST /api/run`、進捗ポーリング、二重起動防止、CSRF トークン
   - 確認：まずモック（ハーネスの代わりに短いダミースクリプト）で起動・進捗・409・異常終了表示を確認。実確認は本人の許可を得て1件だけ実行する
4. **仕上げ**：setup-guide への起動手順追記、切り分け表への追加、Windows 実機確認
   - 確認：Windows／Linux 両方で一覧表示と1件実行が通ること

## 10. 決定事項（2026-12-27 本人決定）

| 項目 | 決定内容 |
|---|---|
| ポート番号 | 既定ポートは `harness/config.json` の `webui_port` に記載（既定値 8765）。`--port` による上書きも可。使用中ならエラー表示 |
| 成果物の Markdown 表示 | v1 は生テキスト。見出し・表が読みにくければ次版で簡易レンダリング |
| 取得（fetch）の UI 指示 | v1 は実行時の自動取得のみ。未取得 issue を一覧に出したい場合に次版で「取得だけ実行」を追加 |
| 複数 milestone／リポジトリ | v1 は config の対象のみ。画面切り替えは config 編集と連動するため次版 |
| 実行中キャンセル | v1 は無し。役割の途中で止めると state の途中状態が残るため、扱いを決めてから次版 |
| 一覧の並び・絞り込み | 番号順＋状態フィルタ（すべて／未要約／失敗／完了）を v1 に入れる |
| 起動方法の案内 | setup-guide と README の両方。setup-guide の運用ルール付近に短く追記 |

## 参考：根拠とした現行仕様

- CLI：`harness.py --items <番号,...> [--reset-failed] [--limit N] [--status] [--fetch-only]`
- 状態：`state.json`（`items[<番号>].status` は pending／translated／planned／drafted／reviewed／fixed／verified／done／failed、`roles`、`credits_total`、`verdict`、`translation`）
- 記録：`run-log.jsonl`（役割ごとに ts、item、role、credits、tokens、ok を即時追記）
- 成果物：`outputs/run/{owner}/{repo}/{milestone}/{番号}/` 配下に `input_issue.md`、`translated.md`、`plan.md`、`draft.md`、`review.json`、`final.md`、`logs/`
- タイトル：`input_issue.md` 先頭の `# ...` 見出し
