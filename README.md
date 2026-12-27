# 成果物一式 — Copilot マルチエージェント環境（2026-11-18）

Copilot マルチエージェント環境の実装一式です。セットアップは `docs/setup-guide.md` の手順に従ってください。対応 OS は Linux と Windows です（どちらも実機確認済み。Windows は 2026-12-27 に要約まで完走を確認。OS 別のコマンド・設定方法は setup-guide に分けて記載しています）。

要約状況の確認と実行指示はブラウザからもできます（Web UI：`harness/webui.py`、`http://127.0.0.1:8765/`、ローカル専用）。起動手順は `docs/setup-guide.md` の各 OS 手順5と「共通：Web UI」、困ったときは同ファイルの切り分け表を参照してください。

## 構成

| パス | 内容 |
|---|---|
| `.github/agents/` | エージェント定義5種（translator／planner／writer／reviewer／fixer）。リポジトリにそのまま配置できる形 |
| `harness/` | ハーネスの実装（harness.py／fetcher.py／github_client.py／copilot_runner.py／validate.py／webui.py／config.json／README／guidelines/）。外部プロジェクトに依存せず自己完結（取得の認証は環境変数 `GITHUB_TOKEN`）。GitHub からの取得→翻訳→計画→執筆→レビュー→修正→検証まで一気通貫。モデルは claude-sonnet-5.5 固定、予算ガード warn 300／stop 600 |
| `docs/setup-guide.md` | **セットアップ手順**（事前確認→定義配置→VS Code試行→CLI導入→ハーネス配置→運用ルール→チェックリスト） |
| `docs/harness-design.md` | ハーネス設計書（全12章・決定事項含む） |
| `docs/webui-design.md` | 要約状況確認・実行指示 Web UI の設計書（2026-12-27）。ステップ1〜3（一覧、成果物閲覧、実行制御）は実装済み（`harness/webui.py`）で、Windows／Linux とも実機確認済み |
| `docs/ai-engineering-stages-report.pdf` | AIエンジニアリングの段階レポート（A4・11ページ） |
| `outputs/run/` | 実行結果の保存先。既定では `outputs/run/{fetch.owner}/{fetch.repo}/{fetch.milestone}/{issue番号}/` に件ごとの成果物が入り、状態（state.json）と呼び出し記録（run-log.jsonl）は milestone フォルダ直下に置かれる。直下に平置きの要約 final 21件＋翻訳 translated 21件＋state.json は、2026-11-18 の本実行の成果物（履歴。21件すべて検証通過） |
| `outputs/run-aligned/` | ガイドライン準拠版の再実行成果物（履歴。要約 final 18件＋翻訳 translated 18件＋state.json）。ガイドライン全文をプロンプトに埋め込み、構成は「課題概要／原因／対応方針」、AI明示・#参照リンク化つき。残り3件（#5566・#5598・#5599）は予算ガード停止とタイトル形式のため未完了 |

## 実証結果の要点

- 試行：4役割×3件を Copilot CLI で完走。reviewer が writer の日付誤り・根拠のない断定を検出。
- 本実行：残り21件を自作ハーネスで完走。検証8項目すべて通過、予算ガード warn 300 が設計どおり発動（stop 600 には未達）。その後、取得工程（GitHub から直接取得し、既存の取得済みデータと全件バイト一致を確認）と翻訳工程（21件すべてコードブロック完全一致で検証通過）を追加し、まっさらな状態から2件で一気通貫の実証済み。
- 既知の仕様差：CLI 1.0.113 では `.agent.md` の `handoffs` が無視される（VS Code では有効）。役割遷移は対話型では人が、バッチ実行ではハーネスが実行する。
