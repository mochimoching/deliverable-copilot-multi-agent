# セットアップ手順 — Copilot マルチエージェント環境

初めてセットアップする人向けの手順です。どの環境でも、まず対話型（VS Code）で型を作り、次にバッチ実行（CLI）へ進みます。
根拠：試行・本実行で確認した挙動。

対応 OS は Linux と Windows です。ハーネスは Python 標準ライブラリのみで書かれており、OS 固有のコードはありません。ただし**実機で動作確認済みなのは Linux のみで、Windows 手順は未検証**です（確認が済んだらこの注記を外します）。OS で異なる部分は「Linux：」「Windows：」と分けて書き、コマンド例は Linux（bash）と Windows（PowerShell）を併記します。VS Code での対話型利用は OS 共通です。

## 0. 構成要素と必要なもの

- エージェント定義5ファイル（`.github/agents/` の translator／planner／writer／reviewer／fixer）
- ハーネス一式（`harness/` の harness.py／fetcher.py／github_client.py／copilot_runner.py／validate.py／config.json／guidelines/）
- 必要なもの：Copilot のシートが割り当てられた GitHub アカウント、VS Code（対話型）、Copilot CLI（バッチ実行）、Python 3（バッチ実行）、Git。Copilot CLI を npm 経由で入れる場合は Node.js も必要です
- Python のコマンド名は OS で異なります。Linux は `python3`、Windows は通常 `python` です（以下、実行例は両方を併記します）

## 1. 事前確認

1. 対象アカウントで GitHub にログインでき、対象リポジトリにアクセスできること。
2. Copilot のシートが割り当てられていること（VS Code で Copilot が応答すればよい）。
3. CLI を使う場合、所属プラン／組織で CLI が有効になっていること（組織管理下のアカウントではポリシーで制御される）。
4. AI Credits の上限と課金方針を確認しておくこと。プランによっては月枠を使い切っても追加利用が自動で止まらない場合があるため、実行中は消費を記録し、想定外に減りが速ければ上限を待たずに管理者・組織へ相談する。
5. `.agent.md` の frontmatter（`tools`／`handoffs`／`model` 等）の現行仕様を公式ドキュメントで確認すること。項目の効き方は実行面（VS Code／CLI／cloud）とバージョンで差がある。たとえば CLI では `handoffs` が無視される版がある（役割遷移は人が送るか、ハーネスが実行する前提で設計する）。

## 2. 手順A：エージェント定義の配置

1. 対象リポジトリに `.github/agents/` フォルダを作り、定義5ファイルをコピーする。
   - `translator.agent.md`（全文翻訳のみ。要約・省略はしない）
   - `planner.agent.md`（計画のみ。読み取り・検索だけ）
   - `writer.agent.md`（計画に沿った実装・執筆）
   - `reviewer.agent.md`（JSON の修正指示だけを返す。読み取り・検索だけ）
   - `fixer.agent.md`（レビューJSONの範囲だけ修正）
2. CLI でも同じ定義を使う場合は、ユーザーフォルダ配下にも置ける。配置先は OS で異なる（Linux：`~/.copilot/agents/`、Windows：`%USERPROFILE%\.copilot\agents\`）。ただし**定義を二重管理しない**。正本はリポジトリ側に置く。
   - コピー例（リポジトリのルートで実行）：
     - Linux：`mkdir -p ~/.copilot/agents && cp .github/agents/*.agent.md ~/.copilot/agents/`
     - Windows（PowerShell）：`New-Item -ItemType Directory -Force "$env:USERPROFILE\.copilot\agents"` のうえで `Copy-Item .github\agents\*.agent.md "$env:USERPROFILE\.copilot\agents\"`
3. 配置後、VS Code のチャットで各エージェントが選択肢に出ることを確認する。CLI では `copilot --agent <名前>` で呼べることを最小プロンプトで確認する。

## 3. 手順B：対話型の試行（VS Code）

1. 実作業から小さい案件を1件選ぶ（目安：半日以内に人の目で正否を判断できるもの）。
2. 流れは planner →（人が承認）→ writer →（人が承認）→ reviewer →（revise なら）fixer。各遷移は人が送る。自動マージはしない。
3. VS Code では `handoffs` が効くため、定義に沿った遷移が出るかを確認する。
4. 試行の記録を残す：面（VS Code／CLI／cloud）、消費 credits、reviewer の verdict と指摘件数、fixer が範囲外を触らなかったか、人の手戻し回数。
5. 成功基準：全遷移が定義どおりに動く／reviewer が JSON のみ返す／fixer が指摘範囲外を変更しない／消費が記録できる。2〜3件で型が固まれば試行は完了。

## 4. 手順C：Copilot CLI の導入（バッチ実行の下準備）

1. 導入方法は公式の現行手順に従う（導入時に公式リファレンスで確認）。
   - Linux：npm（`npm install -g @github/copilot`、Node.js が前提）等。
   - Windows：winget、または npm（`npm install -g @github/copilot`、Node.js が前提）等。**未検証**：npm 経由では `copilot.cmd` というシム経由の起動になる場合があり、ハーネス（Python の subprocess）からそのまま起動できるかは確認中。起動できない場合は、手順Dの `copilot_bin` に実行ファイルの実パスを書くことを試す。
2. `copilot login` で、作業に使うアカウントでログインする。複数のアカウントを使い分ける環境では、ログイン中のアカウントを取り違えないこと。
3. 疎通確認は表示上の状態ではなく、最小の実呼び出し（短い応答を求めるプロンプト）で行い、消費 credits が表示されることを確認する。
4. 利用できるモデルはプランと組織設定で変わる。**ハーネスの config のモデル名は、実際に呼べることを確認してから固定する**（例：呼べたモデルが `claude-sonnet-5.5` なら、その名前を設定する）。

## 5. 手順D：ハーネスの配置（バッチ実行）

1. 前提：Python 3 が使えること（Linux：`python3 --version`、Windows：`python --version` で確認。Windows で `python` が Microsoft Store の案内を開く場合は、python.org 等から導入し直す）。ハーネス一式を作業フォルダにコピーする。
2. `config.json` の見直しポイント（項目名は実装どおり）：
   - `model`：手順Cで確認した、実際に呼べるモデル名に合わせる。
   - `copilot_bin`：Copilot CLI の実行ファイル。既定値は `copilot`（PATH から探す。Windows でも PATH 検索は効く）。PATH にない環境では、ハーネスが `~/.local/bin/copilot` も探す（これは Linux/macOS 向けの追加措置）。どちらにもない場合だけ、導入先のパスを直接書く。
   - `input_base`：入力ファイル（原文と差分）の置き場所。自分の題材の置き場所に書き換える。
   - `budget_warn_credits`／`budget_stop_credits`：予算ガード。自分のプランの月枠に合わせて決める。目安は「月枠の2割で警告、4割で停止」程度から始め、消費ペースを見て調整する（月枠1,500 の例：warn 300／stop 600）。
   - `diff_max_chars`（入力の切り捨て上限）／`input_warn_chars`（入力サイズ警告の閾値）：題材の平均的な入力サイズに合わせて調整する。
   - `required_sections`／`summary_template_sections`：成果物の必須セクションとテンプレート。現行値はガイドラインの構成（課題概要／原因／対応方針）にそろえてある。題材が変われば差し替える。
   - `guidelines_dir`／`guideline_files`：役割の基準になるガイドラインの置き場所。ガイドライン3本（TRANSLATION／SUMMARY／REVIEW）はハーネスの `guidelines/` に同梱され、既定は相対指定の `guidelines`（ハーネスの置き場所を基準に解決）。ハーネスが実行時に読み込んでプロンプトに全文を渡す。別の場所に置く場合はここを書き換える（絶対パスも可）。
   - `exclude_issues`：実行対象から外す件の指定。対象リストの作り方に合わせて見直す。
   - `call_timeout_sec`（呼び出しの上限時間）／`format_retries`（形式不適合時の再実行回数）／`diff_change_warn_ratio`（fixer の変更量の警告比率）：通常は既定のままでよい。
3. 題材アダプタ：入力は「原文＋差分」の組み立て前提になっている。別の定型作業に使う場合は、入力ファイルの組み立て部分だけを題材に合わせて差し替える（進行・検証・予算ガードはそのまま使える）。
4. 実行は必ず小規模（`--limit 2`）から。検証8項目と再開（done スキップ）が働くことを確認してから件数を広げる。実行例（`harness/` フォルダで実行）：
   - Linux：`python3 harness.py --limit 2`
   - Windows（PowerShell）：`python harness.py --limit 2`
5. 成果物と状態は、既定ではリポジトリルート基準の `outputs/run/{fetch.owner}/{fetch.repo}/{fetch.milestone}/{issue番号}/` に残る（状態と呼び出し記録は milestone フォルダ直下。config の fetch に owner/repo/milestone が欠けている場合は従来の `harness/runs/` にフォールバックし、`--runs-dir` で明示指定もできる）。バッチごとに消費合計を記録する。
6. 取得と翻訳の設定（題材が GitHub issue の場合）：入力はハーネス自身が GitHub から取得できます（取得用のクライアントも同梱で、外部プロジェクトには依存しません）。認証は環境変数 `GITHUB_TOKEN` に Personal Access Token を設定するのが本線です。設定はハーネスを実行するターミナルで行います（Linux：`export GITHUB_TOKEN=<Personal Access Token>`、Windows PowerShell：`$env:GITHUB_TOKEN = "<Personal Access Token>"`）。永続化したい場合は、Linux はシェルのプロファイル（`~/.bashrc` 等）に export を書き、Windows はユーザー環境変数に登録します（PowerShell：`[Environment]::SetEnvironmentVariable("GITHUB_TOKEN", "<Personal Access Token>", "User")`、登録後はターミナルを開き直す）。いずれの場合も、トークンの実値をリポジトリ内のファイルに書かないこと（一部の Muse 環境では、未設定時にコネクタ経由のフォールバックも働きますが、他の環境では使えません）。`config.json` の `fetch` 節に `owner` / `repo` / `milestone` / `state` / `order` を設定し、`input_base` を null にすると、取得結果が `inputs/` に保存されてそのまま入力になります（`input_base` にパスを指定した場合は従来どおり外部フォルダから読みます）。また、流れには planner の前段に translator（全文翻訳）工程があり、翻訳はコードブロックが原文と完全一致することや見出し構造が保たれていることを機械検証します。役割の基準はガイドライン正本（`guidelines_dir`）をプロンプトに全文埋め込んで渡す方式で、AI明示と #参照のリンク化はモデルに任せずハーネスの後処理で決定的に適用します（要約の構成はガイドラインどおり課題概要／原因／対応方針、バグ issue のみ「バグの発生タイミング」が条件付きで加わります）。翻訳が不要な題材では translator 工程を飛ばせるよう、検証の下限（`translation_min_ratio`）とあわせて config で調整してください。既に要約まで終わっている件に翻訳だけを後から足す場合は、補完モード（`--backfill-translate`）を使います。

## 6. 運用ルール

- planner／reviewer に編集ツールを与えない。「書く側と見る側」の分離をツール権限で担保する。
- reviewer の出力は JSON 固定。fixer はその範囲だけ直す。範囲外の変更が要る場合は、人が判断する。
- 自動マージ・自動コミットはしない。成果物は人が確認してから取り込む。
- 消費 credits はバッチごとに記録する。
- reviewer が「pass なのに指摘を残す」ことがある。ハーネス側で「指摘があれば実効 revise」に正規化してあるので、そのまま使えば指摘が捨てられることはない。

## 7. 詰まったときの切り分け

| 症状 | 確認先 |
|---|---|
| CLI が起動しない／エージェントが選べない | CLI の有効化（プラン／組織ポリシー）、シート割り当て、ログイン中のアカウント |
| モデル名でエラーになる | そのプラン・組織で利用可能なモデル一覧（公式ドキュメント）。config のモデル名を実際に呼べるものに直す |
| `handoffs` で遷移しない | 実行面・バージョンによっては無視される仕様。遷移は人が送るか、ハーネスで実行する |
| 消費が想定より速い | 入力サイズが主因になりやすい（入力が大きい件では単価が2倍近くになることがある）。入力を小さく分ける、予算ガードの stop を下げる |
| ログインが外れている | 表示上の有効期限ではなく実呼び出しで確認し、再ログインする |
| Windows でハーネスから `copilot` を起動できない（未検証） | npm シム（`copilot.cmd`）経由が原因の可能性がある。`copilot_bin` に実行ファイルの実パスを書いて試す。解消したらこの行と冒頭の未検証注記を更新する |

## 8. チェックリスト（実施したらチェック）

- [ ] 対象アカウントでログイン・対象リポジトリへアクセスできる
- [ ] `.github/agents/` に定義5ファイルを配置した
- [ ] VS Code で5エージェントが選択でき、handoffs の挙動を確認した
- [ ] 対話型の試行1件目を完走し、記録を残した
- [ ] CLI を導入し、実呼び出しの疎通と利用可能モデルを確認した
- [ ] config のモデル名・パス・予算ガードを自分の環境に合わせて見直した
- [ ] ハーネスの小規模実行（2件）で検証と再開を確認した
