# ハーネス — 薄い自作ハーネス（Copilot CLI バッチ実行基盤）

設計書 `../docs/harness-design.md` に基づく実装です。
**取得 → 翻訳 → 計画 → 執筆 → レビュー → 修正 → 検証** を Copilot で
一気通貫に回す基盤で、取得は GitHub API（認証済み経路）、以降の5役割
（translator → planner → writer → reviewer → fixer）は件ごとに新規
プロセス（`copilot --agent <役割> --model claude-sonnet-5.5
--output-format json`、プロンプトは標準入力）で直列に回し、決定的検証（validate.py）を通った
件だけを成果物にします。

## ファイル

| ファイル | 役割 |
|---|---|
| `harness.py` | 進行役。対象リスト・状態復元・役割遷移・予算ガード |
| `fetcher.py` | GitHub からの issue 取得。同梱の `github_client.py` で取得し、`inputs/` に保存する |
| `github_client.py` | GitHub API クライアント（標準ライブラリのみ）。認証は環境変数 `GITHUB_TOKEN` が本線（後述） |
| `copilot_runner.py` | Copilot CLI 呼び出しと JSONL 解析（最終応答・credits・tokens の分離） |
| `claude_runner.py` | Claude Code 呼び出しと JSON 解析（最終応答・USD 換算コスト・tokens の分離。#51） |
| `backends.py` | AI サービス（copilot／claude）の定義、モデル・予算の解決、run-log のサービス別累計（#51） |
| `webui.py` | 要約状況確認・実行指示 Web UI（標準ライブラリのみ、127.0.0.1 専用）。一覧・成果物参照・未要約／失敗の選択実行。実行は `harness.py --items ...` を子プロセスで起動する（後述） |
| `validate.py` | 決定的検証8項目（JSONスキーマ、必須セクション、見出し前混入ガード、識別子、計画契約、権限逸脱ほか）＋翻訳検証＋後処理（AI明示・#参照リンク化） |
| `guidelines/` | 役割の基準になるガイドライン3本（TRANSLATION／SUMMARY／REVIEW）。同梱 |
| `config.json` | モデル固定（claude-sonnet-5.5）、予算 warn 300 / stop 600、入力閾値、必須セクション、取得設定（`fetch`）、ガイドラインの場所（`guidelines_dir`、既定は同梱の `guidelines`）等 |
| `targets.py` | 対象（config の `targets`、無ければ `fetch`）の解決。harness／fetcher／webui で共有（#49） |
| `inputs/` | 自前取得の保存先（`<owner>/<repo>/<milestone>/<state>/current/markdown/` に `issues/` と `issues_diff/`） |
| `../outputs/run/` | 実行状態と成果物の保存先（下記） |

## 実行状態と成果物（outputs/run/{owner}/{repo}/{milestone}/）

既定の保存先は、リポジトリルート（ハーネスフォルダの親）基準の
`outputs/run/{owner}/{repo}/{milestone}/` です
（owner/repo/milestone は選択した対象の値。後述の「複数の対象」参照。対象ごとに
状態と予算の累積が分かれます）。config の fetch にこれらが欠けている
場合は、従来の `harness/runs/` にフォールバックします。`--runs-dir` の
明示指定は上書きとして残り、指定時はハーネスフォルダ基準で解決します
（実験用）。

- `state.json`（保存先直下） — 件ごとの状態・役割ごとの成否と usage・検証結果・失敗理由。
  更新は一時ファイル経由の原子的置き換え。中断しても壊れません。
- `run-log.jsonl`（保存先直下） — 呼び出し単位の追記型ログ（時刻・件・役割・AI サービス・単位・コスト・tokens・成否）。
  予算ガードの集計はこの実測値だけを使います。
- `<issue番号>/` — 件ごとの作業フォルダ。
  `input_issue.md` / `input_diff.txt`（入力のコピー）、`translated.md`（全文翻訳）、
  `plan.md`、`draft.md`、`review.json`、`final.md`（最終成果物）、
  `logs/stdout-<役割>.jsonl`（生の JSONL。
  ハーネス自身の書き込みを検証8が誤検出しないようサブフォルダに分離）。

## 使い方

コマンド例は Linux（`python3`）で書いています。Windows では `python3` を
`python` に読み替えてください（PowerShell で実行。Windows 手順は 2026-12-27 に完走確認済みで、
詳細と環境変数の設定方法は `../docs/setup-guide.md` を参照）。

```bash
cd harness
python3 harness.py --status     # 進捗と累積クレジットの確認（呼び出しなし）
python3 harness.py --limit 2    # 先頭2件だけ実行（小規模確認）
python3 harness.py              # 残件をすべて実行（必要なら取得から）
python3 harness.py --items 5158,5514   # 件を指定
python3 harness.py --fetch-only        # GitHub からの取得だけを行う
python3 harness.py --fetch-only --fetch-numbers 5158,5570  # 番号指定で取得
python3 harness.py --fetch-only --check-updates  # 取得＋完了済み件の更新チェック（stale.json に記録）
python3 harness.py --force-items 5158  # 指定件を再取得し、成果物を上書きして翻訳から再実行
python3 harness.py --backfill-translate  # done 済みの件に翻訳だけ補完
python3 harness.py --runs-dir runs-e2e   # 保存先を明示指定して実行（実験用）
python3 harness.py --target spring-projects/spring-batch@6.1.0-RC1 --status  # 対象を選ぶ（省略時は先頭の対象）
python3 harness.py --target batch-6.0 --fetch-only --check-updates      # name を付けた対象の取得
python3 harness.py --backend claude --limit 1          # Claude Code で先頭1件（個人環境用。#51）
python3 harness.py --backend claude --items 5158,5514  # Claude Code で件を指定
python3 harness.py --backend copilot --status          # サービス別の累計を表示（既定は config の backend）
```

### AI サービスの切り替え（`--backend`、#51）

- `--backend copilot|claude` は config の `backend`（既定 `"copilot"`）より優先します。
  不正値はエラー終了（終了コード 2）。**既定は Copilot**（会社環境は Copilot のみ）。
- copilot は `copilot_runner.py`（`copilot --agent <役割> ...`）、claude は
  `claude_runner.py`（`claude -p --output-format json --permission-mode default`、
  プロンプトは標準入力、役割定義 `.github/agents/<役割>.agent.md` の本文は
  `--append-system-prompt`。ツール許可は Copilot 用ルールを `--allowedTools`／
  `--disallowedTools` に変換）。サービス定義と累計の計算は `backends.py`。
- Claude Code はログイン済み（`claude` → /login）が前提です。子プロセスには
  `ANTHROPIC_API_KEY`／`ANTHROPIC_AUTH_TOKEN`・`GITHUB_TOKEN`／`GH_TOKEN` を渡しません。
- サービスごとの設定は config の `backends.copilot`／`backends.claude` にまとめます
  （#53。項目名は両サービス共通で `bin`／`model`／`budget_warn`／`budget_stop`、
  claude だけ `role_prompt`／`extra_args` も）。書かなかった項目は既定値
  （copilot：`copilot`／`claude-sonnet-5.5`／300／600、claude：`claude`／
  `claude-sonnet-5-5`／15／30／`"auto"`／`[]`）。未知のサービス名・項目や
  型の違う値はエラー終了（終了コード 2）。設定の解決は `backends.py` に集約。
  旧形式の平坦なキー（`model`・`copilot_bin`・`budget_warn_credits`・`claude_model`
  など）も後方互換として読みます（両方あれば項目ごとに `backends` 側が優先）。
- 予算ガード・累計の単位はサービスごと：Copilot は credits
  （`backends.copilot.budget_warn`／`budget_stop`）、Claude Code は USD
  （`backends.claude.budget_warn`／`budget_stop`、既定 15／30。`total_cost_usd` は
  API 料金換算の概算）。run-log の各行に `backend`・`unit`・`cost` が入り、
  backend の無い既存行は Copilot として数えます。`--status` は両サービスの
  累計を単位つきで表示します。
- state.json には件・役割ごとに `backend`・`model`、Claude Code の消費は
  `usd`／`usd_total`（Copilot は従来どおり `credits`／`credits_total`）を記録します。
  AI明示は `GitHub Copilot / <モデル>` または `Claude Code / <モデル>` になります。
- Claude Code の生ログは `logs/stdout-<役割>.json`（Copilot は `.jsonl`）。

`--target` は通常実行・`--status`・`--fetch-only`・`--check-updates`・
`--force-items`・`--backfill-translate` 等のすべてに効きます（入力の保存先・
成果物の保存先・除外・予算ガードの累計がその対象のものになります）。
存在しない name を指定するとエラー終了します（終了コード 2、設定済みの
name を表示）。

### 複数の対象（config.json の `targets`、#49）

```json
"targets": [
  {"owner": "spring-projects", "repo": "spring-batch",
   "milestone": "6.1.0-RC1", "state": "closed",
   "exclude_issues": [3757, 4169, 4804]},
  {"name": "batch-6.0", "owner": "spring-projects", "repo": "spring-batch",
   "milestone": "6.0.0", "state": "closed"}
]
```

- 各要素：`owner`／`repo`／`milestone`／`state` は必須、`name` は省略可
  （省略時の表示名は `owner/repo@milestone`）、`exclude_issues` は省略可
  （指定するとトップレベルの `exclude_issues` をその対象だけ置き換える）。
- `fetch` 節は全対象の共通設定（`enabled`／`max_issues`／`max_comments`／
  `max_diff_size`／`order`／`issue_numbers`）として残ります。`targets` がある
  場合、`fetch` の owner／repo／milestone／state は使われません。
- `targets` が無い／空なら、従来どおり `fetch` の owner／repo／milestone／state
  が唯一の対象です（後方互換）。
- name の重複、必須項目の欠落・空、owner／repo／milestone が同じ対象の重複
  （成果物の保存先が衝突するため）は、ハーネス・Web UI の起動時と実行時に
  エラーになります。
- `input_base`（外部入力フォルダ）は共通設定のままです。複数対象で使うと
  全対象が同じ入力を読むので、複数対象では null（自前取得）で使ってください。
- Web UI では、対象が2件以上あると画面上部のリストボックスで切り替えます
  （詳細は `../docs/setup-guide.md` の「共通：Web UI」）。

### Web UI（webui.py）

```bash
cd harness
python3 webui.py               # http://127.0.0.1:8765/ （ポートは config.json の webui_port）
python3 webui.py --port 8780   # ポートを変える場合。停止は Ctrl+C
```

設計は `../docs/webui-design.md`。前提（`GITHUB_TOKEN`）、画面でできること、
切り分けは `../docs/setup-guide.md` の「共通：Web UI」と切り分け表を参照。
Web UI からの実行のハーネス出力は保存先直下の `webui-run.log` に追記されます。
.md プレビュー内の PlantUML 図は、config.json の `plantuml_jar`（既定 null、相対パスは
このフォルダ基準）を設定した場合のみ表示されます。jar の配置・前提は setup-guide の「共通：Web UI」参照。

## 取得工程（fetcher.py）

- 取得は同梱の `github_client.py`（標準ライブラリのみ）で行い、
  外部のプロジェクトには依存しません。認証は2経路あります。
  - **本線：環境変数 `GITHUB_TOKEN`**（Personal Access Token）を
    Authorization ヘッダで送ります。これだけで自己完結します。設定は
    実行するターミナルで、Linux：`export GITHUB_TOKEN=<トークン>`、
    Windows PowerShell：`$env:GITHUB_TOKEN = "<トークン>"`（永続化の方法は
    `../docs/setup-guide.md` の各 OS 手順4参照）。
  - **フォールバック：`GITHUB_TOKEN` が未設定の場合のみ**、Muse
    環境専用の経路（custom.github コネクタの dynamic_credentials
    サロゲート経由）を使います。他の環境では使えないので、その場合は
    `GITHUB_TOKEN` を設定してください。どちらの経路でも、トークンの
    実値がファイルやログに残ることはありません。
- 設定は `config.json` の `targets`（対象ごと：`owner` / `repo` / `milestone` /
  `state`）と `fetch` 節（共通）です。`targets` が無い場合は `fetch` 節の `owner` /
  `repo` / `milestone` / `state`（closed）を使います。共通設定：`order`（asc/desc）/ `max_issues` / `issue_numbers`
  （null なら一覧から取得）/ `max_comments` / `max_diff_size`。
  対象の除外はトップレベルの `exclude_issues`（`targets` の各要素に
  `exclude_issues` があればそちらで置き換え）で、
  取得・処理の両方に効きます。ただし番号を明示した場合
  （`fetch.issue_numbers` または `--fetch-numbers`）は明示指定を優先し、
  除外を適用しません。
- 保存先は `inputs/<owner>/<repo>/<milestone>/<state>/current/markdown/` で、
  `markdown/` 以下のレイアウトは従来の input_base と同一です（#49 で owner を
  追加。同名 repo の別 owner と衝突させないため）。旧レイアウト
  `inputs/<repo>/...` の取得済み入力は読まれないので、再取得してください
  （`inputs/` は git 管理外。通常実行・`--fetch-only`・Web UI の「issue を取得」で
  未取得分として取り直されます。旧フォルダは不要なら削除して構いません）。
  成果物（outputs/run/）の保存先は変わらないので、完了済みの件はそのまま完了扱いです。既にファイルがある件は
  再取得しません（`--force-fetch` の明示指定でのみ取り直します）。
- 通常実行（自前取得モード）では、処理前に未取得分を自動で取得します。
  エラー（レート制限含む）が発生したら、その時点で中止して報告します。

### input_base の意味と移行方法

- `config.json` の `input_base` が **null**（現在の設定）：自前取得モード。
  入力は `inputs/` から読みます。
- `input_base` にフォルダパスを指定：従来モード。外部で取得済みの
  フォルダ（`issues/` と `issues_diff/` を含む場所）から読み、自動取得は
  行いません（`--fetch-only` で `inputs/` へ取得することは可能です）。
- 移行は `input_base` を null に戻すだけです。`inputs/` のレイアウトが
  従来と同一なので、対象リストや処理フローに変更は要りません。

## ガイドラインへの準拠

役割の基準は、ユーザーのガイドラインにそろえてあります。

- **ガイドラインは同梱**：`guidelines/` にある `TRANSLATION_GUIDELINE.md`／
  `SUMMARY_GUIDELINE.md`／`REVIEW_GUIDELINE.md` の3本です
  （`config.json` の `guidelines_dir`、既定は相対指定の `guidelines` で、
  ハーネスの置き場所を基準に解決します。絶対パスで別の場所を指定する
  こともできます。ファイル名は `guideline_files` で変更可）。
  ハーネスは実行時に読み込み、各役割のプロンプトに全文を埋め込んで渡します。
- **分担**：translator は TRANSLATION_GUIDELINE、planner／writer は
  SUMMARY_GUIDELINE が基準です。reviewer は REVIEW_GUIDELINE を渡した
  うえで、プロンプト冒頭で立脚点を「想定読者ペルソナ（Spring Batch を
  業務で2〜3年使う中堅エンジニア）として読んだときのチェック」と明示し、
  観点の優先順位（難しさ・堅苦しさ・業務への効き方を中心に、形式ルールは
  その次）を伝えます。fixer は従来どおり reviewer の JSON 指示の範囲だけ
  を直します。
- **優先順位**：ガイドライン内の出力先・ファイル名・パラメータ等の記述と
  ハーネスの実行契約が衝突する場合は、ハーネス側の契約が優先する旨を
  各プロンプトで明示しています（reviewer の JSON スキーマもハーネスの
  現行契約を維持）。
- **要約の構成**：必須セクションは「課題概要／原因／対応方針」
  （`required_sections`）。「バグの発生タイミング」（`bug_section`）は
  バグ issue（ラベルに bug を含む件）だけの条件付き必須セクションとして、
  writer への指示と検証の両方に反映しています。要約にタイトル行（H1）は
  付けず、`## 課題概要` から始めます（Claude 側成果物の実形式）。
- **AI明示**：翻訳・要約の冒頭に、ガイドライン指定形式の明示を
  ちょうど1行だけ入れます。生成主体は Copilot 側の実態
  （`GitHub Copilot / <モデル名>`）とし、様式は Claude 側成果物に合わせ
  翻訳は `*（...）*`、要約は `*...。*` です。モデルには書かせず、
  ハーネスの決定的後処理で付与し、検証で「冒頭にちょうど1つ」を
  確認します。
- **#参照のリンク化**：Claude 側と同じ決定的後処理を翻訳・要約の
  成果物に適用します（コードフェンス外のみ変換。リンク先は `fetch`
  設定の owner/repo から組み立て）。メタ情報の「**Issue番号**: #N」行は
  Claude 側成果物でもリンク化されていないため対象外です。コード
  フェンス内は変換しないので、翻訳検証のコードブロック完全一致と
  矛盾しません。
- **タイトル**：翻訳タイトルは日本語化し、バッククォートで囲まない
  （ガイドラインのタイトル翻訳ルール。検証でもチェックします）。

## 翻訳工程（translator）

- 状態遷移は `pending → translated → planned → drafted → reviewed →
  (fixed) → verified → done` です。translator は planner の前段で
  `input_issue.md` の本文・コメントを全文翻訳し、`translated.md` を作ります。
- 翻訳の決定的検証（validate.py の `validate_translation`）：
  コードフェンスの数と中身が原文と完全一致すること／見出しレベルの列
  （構造）が原文と一致すること／空でないこと／文字数比率が下限
  （`translation_min_ratio`、既定 0.35）以上であること／タイトルが
  未訳でないこと／タイトルにバッククォートが含まれないこと。
  不合格は理由つきで記録し、形式不適合のリトライは1回まで（他役割と同方針）。
  検証を通った翻訳には、後処理で #参照リンク化と AI明示の付与を行って
  から保存します。
- 既存の done 済みの件への補完は `--backfill-translate` を使います。
  要約工程は再実行せず、件の status も done のまま変えません。成否は
  state の `translation` に、消費は通常の役割記録（roles.translator）と
  run-log に残ります。予算ガードは run-log 全体の累積ではなく
  「補完実行の累積」（開始時点との差分）に warn 300 / stop 600 を適用します。

- 実行前には最小の実呼び出し（preflight）でログイン疎通を確認します。
  失敗したら本実行に入りません。
- 認証エラー・レート制限が出たら粘らず停止します（状態は保存済み）。
- 形式不適合のリトライは役割ごとに1回まで。それ以外は自動リトライしません。

## 再開手順

1. `python3 harness.py --status` で状態を確認する。
2. そのまま `python3 harness.py` を再実行する。`done` の件はスキップされ、
   途中状態の件は最後に成功した役割の次から再開します（二重実行・二重消費なし）。
3. `failed` の件は自動では再実行されません。原因を確認し、直せるものは直してから
   `python3 harness.py --reset-failed` で戻してください（既存の成果物がある段階から再開します）。
4. 予算ガード stop（累積 600 credits）で止まった場合は、上限の見直しが済むまで
   再開しないでください。見直したら `config.json` の値を変更して再実行します
   （コード側で上限を勝手に引き上げることはしません）。

## verdict の正規化

reviewer が `verdict: "pass"` を返しながら issues を残すことがあります
（軽微な指摘のみで合格、という使い方）。その場合、指摘を捨てないため
ハーネスは実効 verdict を `revise` として fixer に回します。reviewer 自身の
判定は state の `verdict_raw` に保持し、review.json は原文のまま保存します。

## 予算ガード

- 累積クレジット（run-log.jsonl の実測合計）が 300 で警告（続行）、
  600 で停止（実行中の件は終えてから、新規の件に入らない）。
- preflight の消費も累積に含みます。

## 題材（初期）

spring-batch 6.1.0-RC1 の closed issue のうち、試行済みの
#3757・#4169・#4804 を除く21件。要約の想定読者は Spring Batch を
業務で2〜3年使う中堅エンジニア。入力は自前取得した原文 issue と
closing diff（#5570 のみ diff なし。本文のみで要約します）。
既存パイプライン（Claude Code版）の成果物は上書きしません
（取得結果の突き合わせ検証でのみ参照しました）。

ガイドライン準拠版の再実行は、当時の保存先 `runs-aligned/`
（`--runs-dir` 指定）で行いました。結果は 18件 done／1件 failed
（#5566：翻訳タイトル内のバッククォートが検証で落ち、リトライ後も
解消せず）／2件未実施（#5598・#5599：予算ガード stop 600 に達したため
開始せず）。消費は run-log 合計 609.80 credits（preflight 2回分を含む）。
再開する場合は、上限の見直し後に `python3 harness.py --runs-dir
runs-aligned` を再実行すれば残件から再開できます（#5566 は
translated.md を消してから `--reset-failed` が必要です）。