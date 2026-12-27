## 1. 要件の要約

Issue [#5558](https://github.com/spring-projects/spring-batch/issues/5558)（`ChunkOrientedStep` のチャンクスキャン中にステップが失敗すると、再起動で残りのアイテムが通知なく失われる）と、その修正差分を要約する記事を作る。想定読者は Spring Batch 歴2〜3年の中堅エンジニアで、ガイドラインの構成に沿い、業務やアップグレードへの影響が伝わる日本語にする。

## 2. 前提と未確認点

**前提**
- 入力は `translated.md` と `input_diff.txt` の2つ。`translated.md` があるため `input_issue.md` は読んでいない。
- 出力ディレクトリ、ファイル名、生成パラメータに関するガイドラインの記述は適用しない。
- バグとして扱う（`type: bug` ラベルがあり、メンテナーも妥当な課題と認めている）。

**issue 本文と diff の齟齬（記事に明記が必要）**
- diff は PR [#5600](https://github.com/spring-projects/spring-batch/pull/5600) のもので、扱うのは「スキャンの最後のアイテムがスキップされて終わり、次のコミット前に失敗すると、再起動でスキップ済みアイテムを再処理する」ケース。
- issue の主症状（スキャン途中で失敗し、アイテム4・5が失われる）を直す本体の変更は、この diff に含まれていない。
- diff の変更前コードには `CHUNK_SCAN_OFFSET` と再起動テストのクラスがすでにある。本体の修正は先に入っていたと読めるが、どの PR・コミットかは入力から確定できない。
- コメントは PR [#5559](https://github.com/spring-projects/spring-batch/issues/5559) を「正しい方向に進んでいる」と評価しているだけで、マージされたかは不明。

**issue 内の訂正**
- 本文は「Spring Batch 5.2.4 では `1, 3, 4, 5`」としているが、メンテナーは v5 では `1, 3, 3, 4, 5`（3が重複）と訂正している。記事は訂正後を採用する。
- つまり v5 との比較では「重複」から「通知されないデータ損失」へのリグレッションになる。

**未確認点（記事では断定しない）**
- バグが発生したコミットは入力にない。`c15bfcea7` は再現環境の `main` の時点であり、[#5493](https://github.com/spring-projects/spring-batch/issues/5493) も混入元とは書かれていない。「入力情報からは特定できない」と記載する。
- 発生バージョンは、6.0.5 で再現が報告されていることまでが事実。最初に混入したバージョンは不明。
- マイルストーンは 6.1.0-RC1 で、`for: backport-to-6.0.x` ラベルがある。6.0.x のどの版に入るかは不明。
- 本体修正後の実際の挙動（`1, 3, 4, 5` になるか）は入力で確認できないため、「期待される動作」として書く。
- AI明示の model_name は、要約を実際に書くモデル名を使う。`translated.md` 冒頭の表記は流用を前提にしない。日付は 2026年12月27日。

## 3. 影響範囲

**読むファイル**
- `translated.md`
- `input_diff.txt`
- ガイドライン（`SUMMARY_GUIDELINE.md`。依頼文に記載の内容）

**書くファイル**
- 要約記事1件。ファイル名は実行契約の指定に従う（依頼文に具体名の記載はない）。

**記事で触れる、修正対象のコード**（いずれも `spring-batch-core` 配下。編集はしない）
- `src/main/java/org/springframework/batch/core/step/item/ChunkOrientedStep.java`
  - `doExecute` のロールバック分岐
  - 追加された `recordScanEndedWithSkip`
- `src/test/java/org/springframework/batch/core/step/item/ChunkOrientedStepScanModeRestartIntegrationTests.java`
  - テストメソッド3件と `TwoChunksConcurrentStepConfiguration` の追加

**利用者への影響**
- `faultTolerant()` でスキップを使い、状態を保存するリーダーを持つチャンクステップ。
- 特に `FaultTolerantStepBuilder` から移行したジョブ。

## 4. 実装手順（writer が要約を書く手順）

1. **AI明示**：先頭にガイドライン指定の書式で1行入れる。
2. **課題概要**
   - 何が起きるか、業務上の影響（ステータスが `COMPLETED` でもデータが欠ける）を最初に示す。
   - チャンクスキャン、`ItemStream#update`、`ExecutionContext`、`read.count`、`skipLimit` は1〜2文で補足する。
   - 再現条件を示す：チャンクサイズ5、アイテム2と4で失敗、`skipLimit(1)`。
   - 表：「v5（訂正後）」「6.0.5」「期待される動作」で、初回の書き込み、再起動後の結果、最終出力を比較する。6.0.5 は初回に1・3がコミットされ、再起動は `readCount=0` で `COMPLETED` になる。
   - PlantUML のシーケンス図を1つ：初回のスキャンから再起動まで。保存位置が5になり、4・5が読まれないことが分かるようにする。
3. **原因**
   - スキャンはアイテムごとに別トランザクションで、コミットのたびにリーダーの状態が保存される。その時点でリーダーはチャンク全体を読み終えている。
   - v5 は `ChunkMonitor` がオフセットを保存していたが、`ChunkOrientedStep` には相当する仕組みがなかった。
   - v5 のオフセットにも、スキップ時に進まないという不備があった。
4. **対応方針**
   - 方針：オフセットは元の仕様に戻さず、コミット件数ではなく読み込み位置を数える（メンテナーのコメント）。
   - diff の内容：スキャンの最後がスキップで終わるとトランザクションがロールバックされ、チェックポイントが残らない。そこで、リーダーが再起動用の状態を持つ場合に限り、スキャンオフセットを読み込み済み件数まで進める。
   - この値はメモリ上に保持され、次のコミットで置き換わる。コミットがなければステップ終了時に保存される。
   - テスト3件の内容を表にまとめる：最後の1件をスキップ、同じケースの並行実行モード、全件スキップ。いずれも10アイテム・チャンク5で、8がスキップ不可の失敗になる。
   - 必要なら、このケース用の図か時系列の表を1つ追加する。issue の再現シナリオとは別だと明示する。
   - 第2節の齟齬を、独立した注記として書く。
5. **バグの発生タイミング**：バグなので記載する。6.0.5 と `main`（`c15bfcea7` 時点）で再現が報告されていること、混入コミットは特定できないことを分けて書く。
6. **仕上げ**
   - クラス名とメソッド名はバッククォートで囲む。
   - [#5558](https://github.com/spring-projects/spring-batch/issues/5558)、[#5493](https://github.com/spring-projects/spring-batch/issues/5493)、[#5559](https://github.com/spring-projects/spring-batch/issues/5559)、[#5600](https://github.com/spring-projects/spring-batch/pull/5600) はリンク形式にし、入力にあるURLを維持する。
   - PlantUML は Markdown に埋め込む。

## 5. 検証方法

コードの実行やテストは行わず、記事を入力と照合する。

- **構成**：AI明示、課題概要、原因、対応方針、バグの発生タイミングがそろっている。
- **事実**：出力順、`read.count`=5、`readCount=0`、バージョン、ラベル、マイルストーンが `translated.md` と一致する。
- **v5 の挙動**：訂正前の `1, 3, 4, 5` を v5 の動作として書いていない。
- **diff**：PR [#5600](https://github.com/spring-projects/spring-batch/pull/5600) を issue の主症状の修正本体として説明していない。齟齬が明記されている。
- **推測の排除**：混入コミット、バックポート先の版、PR [#5559](https://github.com/spring-projects/spring-batch/issues/5559) のマージ状況を断定していない。
- **図表**：アイテム番号、チャンク境界、コミットとロールバックの順序が本文と矛盾しない。PlantUML は開始と終了の記述を含め、構文を目視で確認する。
- **表記**：バッククォートとリンクの漏れがなく、用語補足が各1〜2文に収まっている。
