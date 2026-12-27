# セットアップ手順 — Copilot マルチエージェント環境
- 流れ：対話型（VS Code）で型を作り、次にバッチ実行（CLI）へ進む。対応 OS：Linux / Windows（ハーネスは Python 標準ライブラリのみ）
- **Windows 手順は検証済み**（2026-12-27 に Windows 環境で要約まで完走を確認。Linux も実機確認済み）

## 共通：構成要素・必要なもの・事前確認
- エージェント定義5ファイル：`.github/agents/` の translator（全文翻訳のみ）／planner（計画のみ、読み取り・検索だけ）／writer（計画に沿った実装・執筆）／reviewer（JSON の修正指示だけ、読み取り・検索だけ）／fixer（レビューJSONの範囲だけ修正）
- ハーネス一式：`harness/`（harness.py／fetcher.py／github_client.py／copilot_runner.py／claude_runner.py／backends.py／validate.py／webui.py／config.json／guidelines/）
- 必要なもの：Copilot シート付き GitHub アカウント、VS Code、Copilot CLI、Python 3、Git（npm 導入時は Node.js も）
- 事前確認：対象アカウントでログインでき対象リポジトリにアクセスできる／Copilot シートが割り当てられている（VS Code で応答すればよい）／CLI がプラン・組織ポリシーで有効
- AI Credits の上限と課金方針を確認する。月枠を使い切っても自動で止まらない場合がある。実行中は消費を記録し、減りが速ければ管理者・組織へ相談する
- `.agent.md` の frontmatter（tools／handoffs／model 等）の現行仕様を公式ドキュメントで確認する。効き方は実行面（VS Code／CLI／cloud）とバージョンで違う。CLI では handoffs が無視される版がある（遷移は人が送るかハーネスが実行する）

## 共通：config.json の見直し項目と仕組み
- `backends`：AI サービスごとの設定（#53）。両サービスで項目名をそろえ、予算の単位はサービスで決まる（copilot＝credits、claude＝USD）
```json
"backend": "copilot",
"backends": {
  "copilot": {"bin": "copilot", "model": "claude-sonnet-5.5", "budget_warn": 300, "budget_stop": 600},
  "claude": {"bin": "claude", "model": "claude-sonnet-5-5", "budget_warn": 15, "budget_stop": 30, "role_prompt": "auto", "extra_args": []}
}
```
  - `model`：実際に呼べることを確認したモデル名（既定 copilot `claude-sonnet-5.5`／claude `claude-sonnet-5-5`）。`null` で `--model` を付けず CLI 既定に任せる
  - `bin`：実行ファイル（既定はサービス名 `copilot`／`claude`、PATH 検索）。PATH になければ `~/.local/bin/<サービス名>` も探す（Linux/macOS 向け）。どちらにもなければ実パスを書く
  - `budget_warn`／`budget_stop`：予算ガードのしきい値（既定 copilot 300／600 credits、claude 15／30 USD）。0 以上の数値
  - 書かなかった項目は既定値。未知のサービス名・未知の項目・型の違う値は起動時にエラーで止まる
  - 旧形式の平坦なキー（`model`／`copilot_bin`／`budget_warn_credits`／`budget_stop_credits`／`claude_model`／`claude_bin`／`budget_warn_usd`／`budget_stop_usd`／`claude_role_prompt`／`claude_extra_args`）も後方互換として読む（両方あれば項目ごとに `backends` 側が優先）
- `input_base`：入力（原文＋差分）の置き場所。null なら自前取得して `inputs/` に保存。パス指定なら外部フォルダから読む
- `targets`：要約する対象（GitHub リポジトリ＋milestone）の配列。各要素は `owner`／`repo`／`milestone`／`state`（必須）、`name`（省略可。省略時の表示名は `owner/repo@milestone`）、`exclude_issues`（省略可。その対象だけトップレベルの `exclude_issues` を置き換える）。先頭が既定の対象で、CLI は `--target <name>`、Web UI は画面上部のリストボックスで選ぶ。name の重複・必須項目の欠落・owner/repo/milestone が同じ対象の重複はエラー（起動時・実行時）
```json
"targets": [
  {"owner": "spring-projects", "repo": "spring-batch", "milestone": "6.1.0-RC1", "state": "closed", "exclude_issues": [3757, 4169, 4804]},
  {"name": "batch-6.0", "owner": "spring-projects", "repo": "spring-batch", "milestone": "6.0.0", "state": "closed"}
]
```
- `fetch`：全対象に共通の取得設定（enabled／max_issues／max_comments／max_diff_size／order／issue_numbers）。`targets` が無い／空の場合だけ、従来どおり `fetch` の owner／repo／milestone／state が唯一の対象になる（後方互換）。トップレベルの `exclude_issues` は実行対象から外す件の共通指定
- 取得入力の保存先は `harness/inputs/{owner}/{repo}/{milestone}/{state}/current/markdown/`（#49 で owner を追加。同名 repo の別 owner と衝突しないため）。旧レイアウト `inputs/{repo}/...` の取得済み入力は読まれないので**再取得が必要**（inputs/ は git 管理外。次回の通常実行・`--fetch-only`・Web UI の「issue を取得」で取り直される。成果物 outputs/run/ の場所は変わらず、完了済みの件は完了のまま）
- 予算の目安：`backends.copilot.budget_warn`／`budget_stop` は月枠の2割で警告、4割で停止（月枠1,500 の例：300／600）。`backends.claude` 側（USD）は下記「AI サービスの切り替え」参照
- `diff_max_chars`／`input_warn_chars`：題材の入力サイズに合わせる
- `required_sections`／`summary_template_sections`：既定は課題概要／原因／対応方針。題材が変われば差し替える
- `guidelines_dir`／`guideline_files`：既定は同梱の `guidelines`（相対指定、絶対パスも可）。実行時に全文をプロンプトへ渡す
- `call_timeout_sec`／`format_retries`／`diff_change_warn_ratio`：通常は既定のまま
- 保存先：既定はリポジトリルート基準 `outputs/run/{owner}/{repo}/{milestone}/{issue番号}/`（選択した対象の値。state.json と run-log.jsonl は milestone フォルダ直下で、予算ガードの累計も対象ごと）。対象の owner/repo/milestone が欠けていれば `harness/runs/` にフォールバック。`--runs-dir` で明示指定もできる
- translator 工程（planner の前段）：全文翻訳。コードブロックの原文一致と見出し構造を機械検証する。翻訳だけ後から足す場合は `--backfill-translate`。翻訳不要な題材では工程と検証下限（`translation_min_ratio`）を調整する
- AI明示と #参照のリンク化は、モデルに任せずハーネスの後処理で決定的に適用する。要約の構成は課題概要／原因／対応方針で、バグ issue のみ「バグの発生タイミング」が加わる
- 別の定型作業に使う場合は、入力の組み立て部分だけ差し替える（進行・検証・予算ガードはそのまま）

## 共通：AI サービスの切り替え（GitHub Copilot／Claude Code。#51）
- **既定は GitHub Copilot**。会社環境では Copilot のみ許可されているため、`backend` は `"copilot"` のまま使う。Claude Code は個人環境用
- `backend`：`"copilot"`（既定）または `"claude"`。CLI の `--backend copilot|claude` が config より優先、Web UI は画面上部の「AI サービス」リストボックスで選ぶ（実行のたびに `--backend` を明示して起動する）。それ以外の値はエラーで止まる
- サービスごとの設定は `backends.copilot`／`backends.claude`（上記「config.json の見直し項目」）
- モデル：`backends.claude.model` の既定は `"claude-sonnet-5-5"`（Copilot 側と同じ Sonnet 5.5 系にそろえている）。`null` にすると `--model` を付けず CLI 既定に任せ、事前確認の応答から実際のモデル名を取って AI明示・記録に使う
- `backends.claude.bin`：既定 `claude`。解決方式は Copilot と同じ（PATH → `~/.local/bin/claude` → 設定値）
- `agents_dir`：役割定義の置き場所（既定 null＝リポジトリの `.github/agents/`）。Claude Code では各 `.agent.md` の本文をシステムプロンプトに追記して渡す（frontmatter の `tools` は許可の上限としてだけ使う）
- `backends.claude.role_prompt`：役割定義の渡し方。既定 `"auto"`（`bin` が `.cmd`／`.bat` の npm シム、または本文が長い場合は標準入力の先頭に埋め込み、それ以外は `--append-system-prompt`）。`"arg"`／`"stdin"` で固定もできる
- `backends.claude.extra_args`：Claude Code に追加で渡す引数（既定 `[]`。例：MCP サーバを読ませない `--strict-mcp-config`。使う版で有効か確認してから足す）
- Claude Code 利用時の前提：
  - Claude Code を導入し、**ターミナルで `claude` を起動して /login でログイン済み**であること（サブスクリプション認証）。ハーネスは `ANTHROPIC_API_KEY`／`ANTHROPIC_AUTH_TOKEN` を子プロセスに渡さない（API キー認証＝従量課金に切り替わらないようにするため）。ログインしていないと事前確認で止まり、`/login` するよう案内が出る
  - 利用上限・レート制限に達した場合も事前確認（または実行中の呼び出し）で止まる。時間をおいて再実行する
  - ツール権限は役割ごとに最小限：translator は Read と `translated.md` への書き込みだけ、planner／reviewer は Read／Glob／Grep だけ、writer は `draft.md`・fixer は `final.md` への書き込みだけ。Bash・Web 取得・サブエージェントは常に禁止。`--permission-mode default` で、許可リスト外のツールは非対話実行では拒否される（拒否された呼び出しは run-log の `permission_denials` に残る）。ユーザー設定（`~/.claude/settings.json`）で広い許可を入れていると合算されるため、個人環境の設定も確認する
- 予算ガードの単位の違い：Copilot は **credits**、Claude Code は **USD**（Claude Code が出す `total_cost_usd`。API 料金換算の概算で、サブスクリプションでは実際の請求額ではないが、使用量の目安として予算ガードに使う）。run-log の各行に `backend`・`unit`・`cost` を記録し、累計・warn／stop・概算はサービスごとに別々に数える（合算しない）。#51 より前の run-log の行は Copilot（credits）として数える
- 成果物の AI明示：Copilot では `生成AI(GitHub Copilot / <モデル>)`、Claude Code では `生成AI(Claude Code / <モデル>)`。state.json の件・役割の記録にも実行したサービスとモデル名が残る

## Linux 手順
- **1. エージェント定義の配置**：対象リポジトリに `.github/agents/` を作り、定義5ファイルをコピーする
- CLI でも使う場合はユーザーフォルダにも置く。**二重管理しない**（正本はリポジトリ側）
```bash
mkdir -p ~/.copilot/agents && cp .github/agents/*.agent.md ~/.copilot/agents/
```
- VS Code のチャットで各エージェントが選択肢に出ることを確認する
- **2. 対話型の試行（VS Code）**：小さい案件を1件選ぶ（目安：半日以内に人の目で正否を判断できるもの）。流れは planner →（人が承認）→ writer →（人が承認）→ reviewer →（revise なら）fixer。遷移は人が送る。自動マージはしない
- handoffs に沿った遷移が出るか確認する
- 記録を残す：面（VS Code／CLI／cloud）、消費 credits、verdict と指摘件数、fixer が範囲外を触らなかったか、人の手戻し回数
- 成功基準：全遷移が定義どおり／reviewer が JSON のみ返す／fixer が指摘範囲外を変更しない／消費が記録できる。2〜3件で型が固まれば完了
- **3. Copilot CLI の導入とログイン**：公式の現行手順で導入する（例：`npm install -g @github/copilot`、Node.js が前提）
- `copilot login` で作業用アカウントにログインする（アカウントの取り違えに注意）。`copilot --agent <名前>` で呼べることも最小プロンプトで確認する
- 疎通は表示上の状態でなく最小の実呼び出しで確認し、消費 credits が表示されることを見る。利用可能モデルはプランと組織設定で変わるので、config のモデル名は呼べることを確認してから固定する
- **4. ハーネスの配置と実行**：`python3 --version` で Python 3 を確認し、ハーネス一式を作業フォルダにコピーして `config.json` を見直す
- `GITHUB_TOKEN` を設定する（対象リポジトリの issue を読める Personal Access Token。未設定だとエラーで止まる。実値をリポジトリ内のファイルに書かない）。永続化は `~/.bashrc` 等に export を書く
```bash
export GITHUB_TOKEN=<Personal Access Token>
cd harness
python3 harness.py --limit 2
```
- 実行は小規模（`--limit 2`）から。検証8項目と再開（done スキップ）を確認してから件数を広げる。バッチごとに消費合計を記録する
- **5. Web UI の起動（任意）**：`GITHUB_TOKEN` を設定したのと同じターミナルで起動し、表示された URL をブラウザで開く。内容は「共通：Web UI」参照
```bash
cd harness
python3 webui.py              # 既定ポート（config.json の webui_port、既定 8765）
python3 webui.py --port 8780  # ポートを変える場合
```

## Windows 手順
- **1. エージェント定義の配置**：対象リポジトリに `.github\agents\` を作り、定義5ファイルをコピーする
- CLI でも使う場合はユーザーフォルダにも置く。**二重管理しない**（正本はリポジトリ側）
```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.copilot\agents"
Copy-Item .github\agents\*.agent.md "$env:USERPROFILE\.copilot\agents\"
```
- VS Code のチャットで各エージェントが選択肢に出ることを確認する
- **2. 対話型の試行（VS Code）**：小さい案件を1件選ぶ（目安：半日以内に人の目で正否を判断できるもの）。流れは planner →（人が承認）→ writer →（人が承認）→ reviewer →（revise なら）fixer。遷移は人が送る。自動マージはしない
- handoffs に沿った遷移が出るか確認する
- 記録を残す：面（VS Code／CLI／cloud）、消費 credits、verdict と指摘件数、fixer が範囲外を触らなかったか、人の手戻し回数
- 成功基準：全遷移が定義どおり／reviewer が JSON のみ返す／fixer が指摘範囲外を変更しない／消費が記録できる。2〜3件で型が固まれば完了
- **3. Copilot CLI の導入とログイン**：公式の現行手順で導入する（winget、または `npm install -g @github/copilot`。npm の場合は Node.js が前提）
- npm 経由では `copilot.cmd` というシム経由の起動になる場合があるが、ハーネス（Python の subprocess）からそのまま起動できることを 2026-12-27 に確認済み。起動できない場合は `backends.copilot.bin` に実行ファイルの実パスを書くことを試す
- `copilot login` で作業用アカウントにログインする（アカウントの取り違えに注意）。`copilot --agent <名前>` で呼べることも最小プロンプトで確認する
- 疎通は表示上の状態でなく最小の実呼び出しで確認し、消費 credits が表示されることを見る。利用可能モデルはプランと組織設定で変わるので、config のモデル名は呼べることを確認してから固定する
- **4. ハーネスの配置と実行**：`python --version` で Python 3 を確認する（Microsoft Store の案内が開く場合は python.org 等から導入し直す）。ハーネス一式を作業フォルダにコピーして `config.json` を見直す
- `GITHUB_TOKEN` を設定する（対象リポジトリの issue を読める Personal Access Token。未設定だとエラーで止まる。実値をリポジトリ内のファイルに書かない）。永続化はユーザー環境変数に登録してターミナルを開き直す：`[Environment]::SetEnvironmentVariable("GITHUB_TOKEN", "<Personal Access Token>", "User")`
```powershell
$env:GITHUB_TOKEN = "<Personal Access Token>"
cd harness
python harness.py --limit 2
```
- 実行は小規模（`--limit 2`）から。検証8項目と再開（done スキップ）を確認してから件数を広げる。バッチごとに消費合計を記録する
- **5. Web UI の起動（任意）**：`$env:GITHUB_TOKEN` を設定したのと同じ PowerShell で起動し、表示された URL をブラウザで開く。内容は「共通：Web UI」参照
```powershell
cd harness
python webui.py              # 既定ポート（config.json の webui_port、既定 8765）
python webui.py --port 8780  # ポートを変える場合
```

## 共通：Web UI（要約状況確認・実行指示）
- 起動は各 OS 手順5。ブラウザで `http://127.0.0.1:8765/` を開く（ポートは `config.json` の `webui_port`、`--port` 指定時はその値。起動時に URL が表示される）。停止は起動したターミナルで Ctrl+C
- 前提：実行指示から要約を回す場合は、取得用 `GITHUB_TOKEN` を起動するターミナルで設定しておく（Web UI が起動するハーネスに環境変数が引き継がれる）。一覧・成果物参照だけなら不要
- AI サービスの選択（#51）：画面上部の「AI サービス」リストボックス（GitHub Copilot／Claude Code）で、要約実行に使うサービスを選ぶ。初期値は config の `backend`（既定 Copilot）で、選択はブラウザ（localStorage）に記憶される。累積・予算ガード・概算・一覧の「消費」列は選択中のサービスの値と単位（credits／USD）で表示し、もう一方のサービスの累積は参考として小さく併記する（単位が違うので合算しない）。確認ダイアログと進捗表示にもサービス名と単位が出る。実行中・取得中は切り替えできない。「issue を取得」は AI サービスを使わないので選択の影響を受けない
- 対象の選択：`targets` が2件以上あると、画面上部に「対象」リストボックスが出る。切り替えると一覧・累積 credits・最終更新チェック日時・取得・要約実行・成果物の別タブがその対象のものになる。選択はブラウザ（localStorage）に記憶され、次に開いたときに復元される（設定から消えた対象を記憶していた場合は先頭の対象に戻る）。実行中・取得中は切り替えできない（進捗表示には対象名が出る。実行中にページを開き直すと実行中の対象に合わせて表示する）。対象が1件だけのときはリストボックスを出さず、「対象:」の行だけを表示する
- 取得入力の保存先変更（#49）：旧レイアウトの取得済み入力は読まれないため、更新後に一度「issue を取得」（または CLI の `--fetch-only`）で取り直す。完了済みの件は成果物から完了のまま表示される
- ローカル限定：`127.0.0.1` にのみバインドし、他の PC からは開けない。認証は無いので外部公開しない
- できること：issue 一覧と状態（完了／失敗／未要約／実行中、途中段階、verdict、消費 credits）の確認、状態での絞り込み
- state.json（git 管理外）が無い環境（clone 直後など）でも、成果物フォルダに `final.md` がある件は「完了」（注記「成果物から判定」、verdict・credits は空欄）と表示され、通常の実行ではハーネスも実行対象からスキップする（他の完了件と同じく、選択すれば最初から再実行できる。下記「再実行」）。ただし state.json に失敗・途中段階の記録がある件はその記録を優先する（その final.md は検証を通っていないため）
- できること：成果物（final.md／qa.md／translated.md／review.json／plan.md／draft.md）を参照（表示方法は下記。qa.md は追加質問を保存した件だけ）
- できること：未要約・失敗・完了の件を選んで要約を実行（完了件は最初から再実行。下記「再実行」）。実行前に確認ダイアログで件数と概算 credits（予算ガード超過の警告つき）を確認し、「実行する」を押すまで何も起動しない。失敗件を含む場合は自動で `--reset-failed` 付きの再実行になる
- 失敗件の再実行方法（#57）：失敗件を含むときだけ、確認ダイアログで「途中から再開」（既定。`--reset-failed`、既存の成果物がある段階から続ける）と「最初から再実行」（`--force-items`。issue を再取得し成果物を上書きして翻訳からやり直す。利用枠は1件分フルにかかり、`GITHUB_TOKEN` が必要）を選べる。失敗件が複数なら最初から再実行する件を個別に選べる。指示やガイドラインを変えたのに途中再開で同じ検証失敗を繰り返す件（レビュー済みから再開して writer が再実行されない等）は「最初から再実行」を使う
- 実行中は進捗（対象、完了した役割、今回の消費、経過時間）とログ末尾を表示する。同時に実行できるのは1つまで。予算ガード（warn／stop）はハーネス側で従来どおり効く
- 「issue を取得」ボタン：確認ダイアログの後、`harness.py --fetch-only --check-updates --target <選択中の対象>` を起動し、対象 milestone の未取得 issue を取得する（取得済みは取り直さない。credits は消費しない。`GITHUB_TOKEN` が必要）。新規リポジトリでも Web UI だけで始められる。取得中は要約実行できず、要約実行中は取得できない。完了後は取得件数・エラーを表示し一覧を再読み込みする
- 更新マーク：取得時に完了済み件の GitHub 側の最終更新（updated_at）を確認し、手元の取得時点より新しい件に「更新あり」を付ける（結果は保存先の `stale.json`。次回の取得まで表示が残り、最終チェック日時は画面上部に出る。画面表示のたびには GitHub に問い合わせない）。ラベル変更やコメント追加でも更新扱いになる
- 再実行（#43・#63）：完了済みの件は「更新あり」かどうかによらず選択できる（成果物から判定した完了も含む）。GitHub 側が更新されていなくても、AI サービスやモデルを変えて要約し直したい場合に使う。実行すると issue を再取得し、成果物を上書きして翻訳から再実行する（`--force-items`。未要約・失敗件と同時に選べる）。利用枠は1件分フルにかかり、`GITHUB_TOKEN` が必要。元の成果物は残らない（必要なら事前に退避する）。qa.md は残る。確認ダイアログには「完了済み N 件を最初から再実行」の旨と、更新あり／更新なしの内訳が出る。「更新あり」の件は完了すると「更新あり」が消える。「未要約・失敗をすべて選択」は更新なしの完了件を含めない（従来どおり更新あり件は含む）ので、完了件の再実行は個別にチェックして選ぶ
- API（POST /api/run）：完了件を含める場合は、本文の `rerun_done` に最初から再実行する完了件の番号の配列を入れる（同意の明示。入っていない完了件を含むと 400。完了件以外の番号を入れても 400）。従来の `rerun_stale: true` は更新ありの完了件に限った同意として引き続き受け付ける
- 制約：画面からのキャンセルは無い（止める場合はターミナル側でプロセスを止める）。ターミナルから直接起動したハーネスの「実行中」は検出できないので、同時に両方から実行しない
- 成果物は別タブで開き、.md はテキスト／プレビューを切り替えて表示できる
- 追加質問（#59）：final.md のタブの下部に「追加質問」欄があり、VS Code を開かずに、その要約について AI サービスに質問して回答を表示できる
  - AI サービス：欄のリストボックスで選ぶ（初期値は一覧画面で選んだサービス、未選択なら config の `backend`）。課金は要約実行と同じ（Copilot は credits、Claude Code はログイン済みサブスクリプションの枠）で、**質問のたびに消費する**
  - 文脈：final.md は常に含む。translated.md（翻訳全文）・input_diff.txt（修正差分）・過去の質疑（qa.md）はチェックで選ぶ（無いファイルは選べない）。長すぎる場合は final.md／translated.md は各 6 万文字、差分は 4 万文字で末尾を切り詰め（切り詰めたことは AI に伝え、画面と qa.md にも「一部省略」と出す）、過去の質疑は新しいものから 3 万文字に収まる件数だけ入れる
  - 関連PR・コミット情報（#61）：「関連PR・コミット情報を含める」（既定オフ）にチェックすると、AI は GitHub を直接見られないため、ハーネスが GitHub API で次の順に探索して結果を文脈に入れる（`GITHUB_TOKEN` が必要。credits は消費しない）
    1. issue のタイムラインから、相互参照された PR、コミット参照（closed／referenced）、相互参照された通常の issue（「PR ではない」と明記）を拾う
    2. 同じリポジトリの PR は、マージ先・マージコミットと、コミット一覧（ハッシュ・日時・メッセージ・変更ファイル）を取る。上限は PR 5 件・PR ごとのコミット 30 件、変更ファイルを取るのは全体で 20 コミット（1コミット 30 ファイルまで）
    3. タイムラインに PR・コミットが無ければ、コミット検索（`repo:owner/repo <issue番号>` と、final.md／translated.md／issue タイトルから取った主要クラス名 最大 2 語）にフォールバックし、最大 10 件を「候補であり確定ではない」と明記して入れる（issue の期間内のコミットかも併記）。例：spring-batch #5497 はタイムラインに PR・コミットが無く、番号では見つからないが、クラス名 `DefaultExecutionContextSerializer` で候補が拾える
    4. どれも無ければ「関連PR・コミット情報は見つかりませんでした」と文脈に書き、どの PR・コミットで修正されたかを推測で答えないよう AI に指示する
    - 文脈の上限は 3 万文字（超えた分は他の文脈と同じく末尾を切り詰めて注記）。概算にも文字数が反映される。探索結果は 10 分間キャッシュし、概算と送信で同じ結果を使う（チェックを入れた時点で探索するため、表示まで数秒かかることがある。探索中は送信できない）
    - 認証が無い・API エラー・レート制限の場合：質問は止めず、関連情報なしで続行する。欄に「取得できませんでした」と理由を表示し、AI にも「取得できなかった」と伝え（推測で答えないよう指示）、qa.md にも記録する。エラーの結果はキャッシュしないので、チェックを入れ直すと再探索する
    - qa.md には「文脈：… ＋ 関連PR・コミット情報」と、「関連PR・コミット情報：」の行（見つかった PR・コミット、候補の件数と検索語、見つからない／取得できなかった旨と取得日時）を残す
  - 概算：送信前に「概算 約 …」を表示する（1回あたりの基本分＋文脈1000文字あたりの単価。過去に質問した実績があれば実績で補正）。あくまで目安で、累積＋概算が予算ガードの warn／stop を超える場合は注意・警告を出す。累積が stop に達していると質問できない
  - 保存：「回答を qa.md に追記保存する」（既定オン）で、件の成果物フォルダの `qa.md` に日時・AI サービス・モデル・文脈・消費・質問・回答を追記する。オフにした場合は回答の下の「この回答を qa.md に保存」で後から保存できる（未保存の回答は Web UI を再起動すると失われる）。保存した質疑だけが次の質問の「過去の質疑」に入る。qa.md は一覧の成果物ボタンからも開ける
  - 記録：消費は `run-log.jsonl` に `item: "qa:<番号>"`、`role: "qa"` の行で記録し、予算ガード・一覧の累積に含める（件の要約の消費・state.json とは別に数える）
  - 制約：質問は同時に1つまで。要約実行中・取得中は質問できず、質問の回答待ちの間は要約実行・取得を開始できない。AI には読み取りのみ許可する（ファイルの書き込み・コマンド実行は不可）。質問文は 4000 文字まで。回答待ちの上限は既定 300 秒（`config.json` の `qa_timeout_sec`、30〜900 秒）
  - エラー：認証切れ・レート制限・実行ファイル不在・タイムアウトは、原因と対処（例：Claude Code は `claude` を起動して /login）を欄に表示する。失敗した呼び出しも run-log に記録され（消費があれば累積に入る）、qa.md には書かない
  - 注意：`--force-items`・「最初から再実行」で final.md を作り直しても qa.md は残る（古い要約に対する質疑として残る。不要なら手で削除する）
- PlantUML 図の表示（任意）：既定では無効で、```` ```plantuml ```` ブロックはコードブロックのまま表示する。有効化するには plantuml.jar を用意し、`config.json` の `plantuml_jar`（既定 null）にパスを書く（config.json は都度読み直されるので、Web UI の再起動は不要。成果物のタブを開き直せば反映される）
- 配置の推奨：`harness/plantuml.jar` に置いて `"plantuml_jar": "plantuml.jar"` と書く。絶対パスでもよい。相対パスは harness フォルダ基準。パスの先に jar が無い場合は未設定扱い（コードブロック表示）になる
- jar の入手先：PlantUML 公式リリース（GitHub の plantuml/plantuml の Releases）。セキュリティプロファイル対応のため新しい版を使う
- 前提：Java（11以降推奨）が PATH にあること（`java -version` で確認）。java の場所が違う場合は `plantuml_java`（既定 `"java"`）に実パスを書く（Windows では JSON なので `\` は `\\` と書くか `/` を使う）
- クラス図など一部の図は Graphviz（`dot`）も必要。シーケンス図は不要
- セキュリティ：jar は SANDBOX プロファイルで起動し、`!include`（標準ライブラリの `<...>` 形式以外）・`%getenv` 等の外部ファイル・ネットワーク・環境変数を参照する図は変換しない

## 共通：運用ルール
- planner／reviewer に編集ツールを与えない。「書く側と見る側」の分離をツール権限で担保する
- reviewer の出力は JSON 固定。fixer はその範囲だけ直す。範囲外の変更が要る場合は人が判断する
- 自動マージ・自動コミットはしない。成果物は人が確認してから取り込む
- 消費 credits はバッチごとに記録する
- reviewer が「pass なのに指摘を残す」ことがある。ハーネス側で「指摘があれば実効 revise」に正規化済みなので、指摘が捨てられることはない

## 共通：詰まったときの切り分け
| 症状 | 確認先 |
|---|---|
| CLI が起動しない／エージェントが選べない | CLI の有効化（プラン／組織ポリシー）、シート割り当て、ログイン中のアカウント |
| モデル名でエラーになる | 利用可能なモデル一覧（公式ドキュメント）。config のモデル名を呼べるものに直す |
| handoffs で遷移しない | 実行面・バージョンによっては無視される仕様。遷移は人が送るか、ハーネスで実行する |
| 消費が想定より速い | 入力サイズが主因になりやすい（大きい件では単価が2倍近くになることがある）。入力を小さく分ける、予算ガードの stop を下げる |
| ログインが外れている | 表示上の有効期限でなく実呼び出しで確認し、再ログインする |
| Windows でハーネスから copilot を起動できない | npm シム（copilot.cmd）経由が原因の可能性。backends.copilot.bin に実パスを書いて試す（2026-12-27 の確認ではシム経由のまま起動・完走できた） |
| 事前確認で「Classic Personal Access Tokens (ghp_) are not supported by Copilot」 | 取得用 GITHUB_TOKEN が CLI に渡り、保存済みログインより優先されたため。修正版では CLI 起動時に自動で除外される。旧版の回避策：`--fetch-only` で取得後に環境変数 GITHUB_TOKEN を外して実行する |
| UnicodeDecodeError（'cp932' codec can't decode） | 日本語 Windows で CLI 出力を cp932 復号していたため。修正版で UTF-8 指定に解消。旧版の回避策：環境変数 PYTHONUTF8=1 を設定して実行する |
| Windows で役割がファイルを作成せず短い返答で終わる／ログが JSON でなくプレーンテキスト | 旧版がプロンプトをコマンドライン引数（-p）で渡しており、npm シム（copilot.cmd）経由の cmd.exe 解析で長大な引数が壊れ、後続オプションまで巻き込まれたため。修正版ではプロンプトを標準入力で渡して解消 |
| Claude Code で事前確認が「認証エラー」「/login」で止まる | ターミナルで `claude` を起動して /login でログインする。ハーネスは ANTHROPIC_API_KEY を渡さないため、API キーだけの環境では動かない（意図どおり） |
| Claude Code で役割がファイルを作らず終わる | run-log の `permission_denials` を確認する。許可リスト（書き込みは成果物1ファイルだけ）外の操作が拒否されている。Windows の npm シム経由なら `backends.claude.role_prompt` が auto（標準入力に埋め込み）になっているか確認する |
| Web UI が「ポート <番号> で起動できませんでした」で起動しない | ポートが他のプロセスで使用中。`--port <番号>` で別ポートを指定するか、config.json の `webui_port` を変更する |
| Web UI で状態が途中段階（例：未要約・レビュー済み）のまま止まって見える | 実行が途中で終わった件。選択して再実行すればその段階から再開して完了できる。済んだ役割は呼び直さないので、残りの役割が無ければ消費は事前確認分のみ（fixer 等が残っていればその分も消費） |
| Web UI からの実行が失敗した／止まった | 保存先フォルダ（state.json と同じ場所）の `webui-run.log` にハーネスの出力が残るので、まずそこを見る。画面のログ末尾にも表示される。件の成果物や状態を削除する前に必ずログを確認する |

## 共通：チェックリスト
- [ ] 対象アカウントでログイン・対象リポジトリへアクセスできる
- [ ] `.github/agents/` に定義5ファイルを配置した
- [ ] VS Code で5エージェントが選択でき、handoffs の挙動を確認した
- [ ] 対話型の試行1件目を完走し、記録を残した
- [ ] CLI を導入し、実呼び出しの疎通と利用可能モデルを確認した
- [ ] config のモデル名・パス・予算ガードを自分の環境に合わせて見直した
- [ ] ハーネスの小規模実行（2件）で検証と再開を確認した
