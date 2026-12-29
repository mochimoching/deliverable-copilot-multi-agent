## 1. 要件の要約

- `translated.md` と `input_diff.txt` をもとに、issue #5142 の要約記事を、Spring Batch 歴2〜3年の中堅エンジニア向けに日本語で作る。
- issue の主題は、`StepExecution` の簡易メソッド `getJobExecutionId()` と `getJobParameters()` を非推奨化し、`getJobExecution()` 経由のアクセスに統一すること。
- **issue と diff では対象のクラスもメソッドも異なる。** diff（PR #5533）が非推奨化しているのは `JobExecution.getJobInstanceId()` である。この齟齬の明記が記事の最重要点になる。

## 2. 前提と未確認点

**前提**
- ラベルは `type: task` と `in: core` で、内容も API の整理であるため、バグとは扱わない。「バグの発生タイミング」の節は設けない。
- `translated.md` にコメントの記載はない。メンテナーの見解や議論の経緯には触れない。
- 実行契約の「AI明示と#参照リンク化の扱い」は、具体的な内容が計画への入力に示されていない。writer に渡される実行契約があればそれに従う。

**未確認点（記事で断定しないこと）**
- `StepExecution` の2メソッドが実際に非推奨化されたか。入力の diff に `StepExecution.java` の変更はない。別の commit や PR で対応済みかどうかも、入力からは分からない。
- PR #5533 が #5142 の対応の全体か一部か、また対象が `JobExecution.getJobInstanceId()` になった理由。
- PR #5533 のマージ状況と、収録されたリリース。diff ファイルにあるのは参照日時（2026-09-10）だけで、それが何の日時かは書かれていない。
- issue の「次のメジャーバージョン(7.x)」での削除は提案であり、確定した予定ではない。diff の「version 7.0 で削除予定」は `JobExecution.getJobInstanceId()` だけの記述である。
- commit `90d8959` の詳細。入力にあるのは「イミュータブルなドメインモデルエンティティを導入したリファクタリング」という説明のみ。

## 3. 影響範囲

**記事作成で参照するファイル**
- `translated.md`（主な入力）
- `input_diff.txt`（修正差分）
- `input_issue.md`（訳に疑問がある場合の原文確認用）

**diff の変更対象（記事で扱う内容）**

| 区分 | ファイル | 変更内容 |
|---|---|---|
| 本体（core） | `JobExecution.java` | `getJobInstanceId()` に `@Deprecated(since = "6.1", forRemoval = true)` と代替手段の Javadoc を追加し、TODO コメントを削除 |
| 本体（core） | `MongoJobInstanceDao.java` | `getJobInstance().getId()` 経由の呼び出しに置換 |
| 本体（integration） | `ChunkMessageChannelItemWriter.java` | 同上。内部の `getJobInstanceId()` 自体は残り、非推奨化もされていない |
| サンプル | `StagingItemReader.java`、`StagingItemWriter.java` | 同上 |
| テスト | `SimpleJobTests.java`、`FlowJobTests.java`、`MongoDBJobExplorerIntegrationTests.java`、`ChunkMessageItemWriterIntegrationTests.java` | 同上 |

## 4. 実装手順

1. **入力を読む。** `translated.md` と `input_diff.txt` を通読し、issue の提案と diff の実際の変更を別々に書き出す。
2. **冒頭を書く。** 実行契約の扱いに従って AI 明示を置き、タイトルと issue へのリンクを続ける。
3. **齟齬を整理する。** 次の3点を比較表にまとめ、「対応方針」に置く。課題概要の冒頭にも、齟齬があることを1文で予告する。

   | 観点 | issue の提案 | diff の変更 |
   |---|---|---|
   | 対象 | `StepExecution` の `getJobExecutionId()` と `getJobParameters()` | `JobExecution` の `getJobInstanceId()` |
   | `since` | 6.0 | 6.1 |
   | 削除時期 | 7.x | 7.0 |

4. **「課題概要」を書く。**
   - 同じデータに到達する公開 API が複数あり、使い方が不統一になるという問題を説明する。
   - `StepExecution` → `JobExecution` → `JobInstance` の参照関係と、`JobInstance`（論理的な実行単位）と `JobExecution`（1回ごとの実行）の違いを1〜2文で補足する。
   - issue は3つの取得方法を並べているが、`getJobInstance().getId()` が返すのは `JobInstance` の ID で、`JobExecution` の ID とは別物である。読者が混同しないように注記する。
   - `forRemoval = true` は将来の削除を前提とした非推奨で、コンパイル時に削除予定の警告が出ることを補足する。
5. **図を入れる。** PlantUML のクラス図を1つ埋め込み、3クラスの参照関係と、簡易メソッドがどのデータへの近道かを示す。issue の提案対象と diff の対象は、注記や色で区別する。実行状態の変化を扱う issue ではないため、状態遷移図とシーケンス図は使わない。
6. **「原因」を書く。** 不具合ではなく設計上の冗長さが背景だと明示する。簡易メソッドが薄いラッパーにすぎないことと、コード自体に付加価値を疑う TODO があったことを根拠にする。`90d8959` は関連するリファクタリングとしてリンク付きで触れ、原因とは断定しない。
7. **「対応方針」を書く。** 次の順にする。
   1. issue の提案（非推奨化、フレームワーク内の呼び出しの統一、7.x での削除）
   2. diff の変更内容（本体、サンプル、テストに分けて簡潔に）
   3. 比較表と、「`StepExecution` の2メソッドの非推奨化は、この diff では確認できない」という明記
8. **業務への影響を書く。** 「対応方針」の末尾に、移行の対応表を置く。
   - diff で非推奨化を確認できるもの：`jobExecution.getJobInstanceId()` → `jobExecution.getJobInstance().getId()`
   - issue の提案段階のもの：`stepExecution.getJobExecutionId()` → `stepExecution.getJobExecution().getId()`、`stepExecution.getJobParameters()` → `stepExecution.getJobExecution().getJobParameters()`
   - 置換前後で取得する値は同じである。自作の Reader、Writer、リスナーなどでの使用箇所を検索しておくとよい、と案内する。
9. **表記を整える。** クラス名とメソッド名をバッククォートで囲み、入力にあるリンクを維持する。`#5142` などの参照は実行契約の扱いに従う。

## 5. 検証方法

ビルドやテストの実行は不要で、完成した記事を入力と照合して確認する。

- **構成**：課題概要、原因、対応方針がそろい、バグの発生タイミングの節がないこと。
- **齟齬**：対象メソッド、`since`、削除時期の違いが明記されていること。「`StepExecution` の2メソッドが非推奨化された」と読める記述がないこと。
- **正確性**：クラス名、メソッド名、バージョン、変更ファイルが `input_diff.txt` と一致すること。`JobInstance` の ID と `JobExecution` の ID を混同していないこと。
- **推測の排除**：「2. 前提と未確認点」の未確認点を、事実として書いていないこと。
- **図表**：PlantUML が `@startuml` と `@enduml` で閉じられ、参照の向きが `StepExecution` → `JobExecution` → `JobInstance` であること。Markdown の表が崩れていないこと。
- **読者への適合**：用語の補足が1〜2文に収まり、アップグレード時に何をすればよいかが伝わること。
- **表記**：AI 明示、バッククォート、リンクが実行契約とガイドラインに沿っていること。
