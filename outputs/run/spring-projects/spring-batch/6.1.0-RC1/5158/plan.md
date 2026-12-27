## 1. 要件の要約
- Issue #5158（Spring Batch 6.1.0-RC1、closed、`type: bug`）を、SUMMARY_GUIDELINE の想定読者（Spring Batch 業務歴2〜3年の中堅エンジニア）向けに日本語で要約する。
- 構成は「課題概要／原因／対応方針／バグの発生タイミング」。
- この計画を元に writer が要約本文を書く。この段階では本文もファイルも作らない。

## 2. 前提と未確認点
- 実行契約が優先される。出力先ディレクトリ、ファイル名、temperature などのガイドライン記述は適用しない。
- AI 明示は先頭に1行入れる。形式は `*（このドキュメントは生成AI(model_name)によってyyyy年mm月dd日に生成されました）*`。
  - 生成日は実行日の 2026年12月27日とする。
  - モデル名は writer が自分の実モデル名を記載する。translated.md 冒頭の「GitHub Copilot / Claude Sonnet 5.5」を流用してよいかは未確認。
- **issue 本文と diff に齟齬がある。** 要約で明記する。
  - diff の参照元は PR #5318（answndud、2026-03-05）。これは不採用の PR である。
  - fmbenhassine のコメント8によると、実際の修正はコミット `57558bd35` で、別のアプローチを採っている。
  - 実修正は `PartitionStep` で「ハンドラー結果」と「過去実行で完了済みのパーティション」の和集合を集約する方式。パーティション名をキーにして二重カウントを避ける。`RemoteStepExecutionAggregator` も変更されている。
  - 一方 diff は `SimpleStepExecutionSplitter.split()` が完了済みを返すよう変更し、`AbstractPartitionHandler` で完了済みを再実行せず戻り値に含めている。
  - メンテナーは「`split()` は再起動が必要な実行のみ返す」仕様を変えたくないと明言している。diff はその仕様を変えている。
  - `57558bd35` の diff は入力にない。実際にマージされた変更ファイルやコードは推測しない。
- バグ発生バージョンは確定していない。
  - 報告は batch 6.0.0 で、本文に「batch 5 でも発生」とある。5.x のどのバージョンからかは不明。
  - 発生元コミットも入力にない。「入力からは特定できない」と書く。
  - バグ導入コミットのリンクは作れない。リンクできるのはコメント8の修正コミット `57558bd35` だけだが、完全な URL は入力にない。URL を推測で補わない。
- 原因の位置づけに経緯がある。
  - コメント1は、再起動時は意図された動作だとした。
  - コメント3でメンテナーが、ジョブが FAILED のままになる点を理由にバグと判断した。
  - 本文は「`SimpleStepExecutionSplitter` が完了済みをフィルタする」としている。コメント8は「真のバグは `PartitionStep`」としている。この差は時系列で整理して書く。
- 関連リンクの扱い。
  - #4831 は関連 issue。
  - #5318 は、コメント6では issue 形式のリンク `.../issues/5318` だが、diff 側は `.../pull/5318`。入力のリンクを維持しつつ、PR である旨を補足する。
  - サンプルリポジトリ（brian-mcnamara/SpringBatch6、shutdownAggregator ブランチ）と、235行目へのリンクも維持する。
- 「#参照リンク化」は #4831、#5318 を `https://github.com/spring-projects/spring-batch/issues/XXXX` 形式にする。
- 補足が必要な概念の範囲は writer の判断に委ねる。

## 3. 影響範囲
- 入力（読み取りのみ）
  - `translated.md`
  - `input_diff.txt`
  - `input_issue.md`（translated.md があるため不要）
- 出力
  - writer が要約本文を返す。ファイルは作らない。
- diff が触るファイル（要約で言及）。いずれも不採用 PR #5318 のもの。
  - `spring-batch-core/.../partition/support/AbstractPartitionHandler.java`
  - `spring-batch-core/.../partition/support/SimpleStepExecutionSplitter.java`
  - テスト: `PartitionStepTests`、`SimpleStepExecutionSplitterTests`、`TaskExecutorPartitionHandlerTests`
- 実修正が言及しているクラス（コメント8より）
  - `PartitionStep`
  - `RemoteStepExecutionAggregator`
  - `SimpleStepExecutionSplitter`
  - `PartitionHandler`

## 4. 実装手順（writer が要約を書く手順）
1. 先頭に AI 明示1行を置く。
2. **課題概要**
   - リモートパーティションで、コントローラーが停止している間にワーカーが完了し、その後再起動すると、アグリゲーターに空の `StepExecution` リストが渡る。
   - その結果、全パーティションが成功していてもコントローラージョブが FAILED のままになる点を書く。
   - 補足は1〜2文ずつ入れる。
     - リモートパーティション（コントローラー／ワーカー）
     - アグリゲーター（`StepExecutionAggregator`）
     - `SimpleStepExecutionSplitter` の再起動時の役割
   - 実務への影響も書く。Pod 強制終了後の再起動、バッチのメトリクス（書き込み件数）、5.x からのアップグレードに関わる点。
   - コメント8の副次的な問題も含める。完了1件＋失敗1件（各3件書き込み）の場合、再起動後の `writeCount` が 6 でなく 3 になる。
   - 表を使う。
     - 再起動時の run1／run2 の `writeCount`・ステータス比較。
     - 議論の経緯（意図通りか、バグか）。
   - PlantUML のシーケンス図を使う。「初回実行 → コントローラー停止 → ワーカー完了 → 再起動 → splitter が空を返す → アグリゲーターへ空リスト」の流れ。図は md に埋め込む。状態遷移図も補助的に使ってよい。
3. **原因**
   - 時系列で2段階に分けて書く。
     - 報告時点の認識は、`SimpleStepExecutionSplitter` が COMPLETED のパーティションを除外すること。
     - メンテナーの結論は、`split()` は仕様通りで、`PartitionStep` が「今回実行したパーティション」と「集約すべきパーティション」を同一視していること。
   - 再起動時に後者が前者に潰れ、アグリゲーターの入力と集約メトリクスが誤る。
   - `RemoteStepExecutionAggregator` が現在の `JobExecution` 以外を破棄していたことにも触れる。
4. **対応方針**
   - 入力 issue（translated.md）の内容を要約する。実修正 `57558bd35` の方針は次の通り。
     - ハンドラー結果と過去実行の完了済みパーティションの和集合を集約する。
     - パーティション名で重複を排除する。
     - `RemoteStepExecutionAggregator` に小変更を加える。
     - `split()` の契約は変えない。理由は、`split()` が完了済みも返すと、直接呼ぶ `PartitionHandler` が完了済み作業を再ディスパッチしてしまうため。
   - 次に `input_diff.txt` の内容（PR #5318）を要約する。
     - `SimpleStepExecutionSplitter` が、別 `JobExecution` の完了済みパーティションも `split()` の結果に含める。
     - `AbstractPartitionHandler.handle()` が COMPLETED を除外して `doHandle` に渡し、結果に完了済みを合流する。
     - 追加テストは、全パーティション完了後の再起動で集約数が 2 になること、再実行されないこと。
   - 両者を統合する。
   - **齟齬は明記する。** diff は不採用 PR #5318 のもので、実際のマージ内容（`57558bd35`）とアプローチが異なる。特に `split()` の契約が逆である。diff だけでは実修正の変更ファイルは確認できない。
   - 表で「採用された修正」と「diff（PR #5318）」を比較する。
5. **バグの発生タイミング**（`type: bug` なので記載する）
   - 確認できる範囲は、6.0.0（Spring Boot 4.0.0／JDK21）で報告され、5.x でも発生すること。
   - 導入コミットは入力から不明と明記し、推測しない。
   - 修正は 6.1.0-RC1、コミット `57558bd35`。
6. 体裁
   - クラス名・メソッド名はバッククォートで囲む。
   - 入力にあるリンクは維持する。
   - #4831 と #5318 はリンク化する。
   - 文体は技術的に正確で堅すぎないものにする。

## 5. 検証方法
- AI 明示が先頭にあり、日付が 2026年12月27日であること。
- 「課題概要／原因／対応方針／バグの発生タイミング」がすべてあること。
- 図（PlantUML）と表が少なくとも1つずつあり、PlantUML のコードブロックが閉じていること。
- 齟齬の明記
  - diff（PR #5318）と採用修正（`57558bd35`）の違いが書かれていること。
  - `split()` の契約が逆である点が書かれていること。
- 事実の裏取り
  - 数値、日付、名前、コミットハッシュが translated.md／input_diff.txt と一致すること。
  - 入力にない情報（導入コミット、5.x の具体的バージョン、`57558bd35` のコード詳細）が補われていないこと。
- 書式
  - クラス名・メソッド名がバッククォートで囲まれていること。
  - 元のリンク（サンプルリポジトリ、#4831、#5318）が維持されていること。
- 補足説明が、基本概念の説明過多や、補足不足になっていないこと。
