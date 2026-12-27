## 課題概要

対象Issue: [#5527](https://github.com/spring-projects/spring-batch/issues/5527)（リトライなしのスキャンモードにおける誤解を招くログ）

`ChunkOrientedStep` で、スキップ可能な例外が想定どおりにスキップされ、ジョブが `COMPLETED` で終わる場合でも、障害が起きたように見えるログが出るという課題です。

**スキャンモードとは**: チャンクの書き込みが失敗したときに、いったんロールバックし、次のトランザクション以降で1アイテムずつ処理し直して、スキップすべきアイテムを特定する動作です。

発生する条件は次のとおりです。

- ライターが専用の例外（再現例では `DeliberateSkipException`）をスローする
- その例外はスキップ可能に設定されている
- `.retryable(...)` は一切設定していない

このとき、次のログが出力されます。

```text
INFO  ... ChunkOrientedStep - Retry exhausted, entering scan mode for next transaction
      org.springframework.core.retry.RetryException: Retry policy for operation 'Retryable write operation' exhausted; aborting execution
ERROR ... ChunkOrientedStep - Rolling back chunk transaction
      org.springframework.core.retry.RetryException: Retry policy for operation 'Retryable write operation' exhausted; aborting execution
INFO  ... ChunkOrientedStep - Rollback complete, scan will execute in next transaction
INFO  ... ChunkOrientedStep - Executing scan in new transaction after rollback
```

リトライを設定していないのに `Retry exhausted`（リトライ枯渇）や `RetryException` が現れるのは、デフォルトのリトライポリシーが「リトライ0回」として動くためです。実際の意味は「書き込みが失敗し、スキップポリシーがその例外を受け入れた」ということだけです。

非推奨の `TaskletStep` / `FaultTolerantChunkProcessor` のパスでは、対応する遷移は例外引数なしの `DEBUG` ログで、通常の本番設定ではほぼ見えません。そのため、次のような影響が考えられます。

- `ERROR` を検知するログ監視で、正常なスキップが障害として通知される可能性がある
- 非推奨のチャンクビルダーから `ChunkOrientedStep` へ移行すると、同じ処理なのにスタックトレースが出るようになり、戸惑う可能性がある

再現用プロジェクトは [spring-batch-skip-logging-reproducer.zip](https://github.com/user-attachments/files/31918730/spring-batch-skip-logging-reproducer.zip) としてIssueに添付されています。

```plantuml
@startuml
participant "ChunkOrientedStep" as Step
participant "ItemWriter" as Writer
participant "SkipPolicy" as Policy

== チャンクのトランザクション ==
Step -> Writer : チャンクを書き込む
Writer --> Step : スキップ対象の例外\n（RetryException でラップされる）
Step -> Policy : shouldSkip(原因例外, -1)
Policy --> Step : true
note right of Step
  修正前: INFO "Retry exhausted, ..."（例外あり）
  修正後: DEBUG "Skipped item encountered, ..."（例外なし）
end note
Step -> Step : スキャンモードに入り、ロールバック
note right of Step
  修正前: ERROR "Rolling back chunk transaction"
  修正後: この ERROR は出ない
end note

== 次のトランザクション以降 ==
Step -> Writer : 1アイテムずつ書き込む（スキャン）
@enduml
```

## 原因

`ChunkOrientedStep` のログ出力に、次の2つの問題がありました。

1. **`writeChunk` のメッセージとレベル**: 例外が `RetryException` で、その原因がスキップ可能な場合、実際のリトライ設定に関係なく、`Retry exhausted, ...` を `INFO` で例外付きで出力していました。
2. **ロールバック時の `ERROR`**: `processChunkSequentially` と `processChunkConcurrently` の `catch` ブロックが、スキャンへ進む想定内のロールバックかどうかを判定する前に、無条件で `ERROR` を出力していました。

## 対応方針

メンテナーは妥当な課題と認め、v5との違いがあるためログレベルを見直すべきで、次のリリースで修正する予定とコメントしています。

以下は、[PR #5530](https://github.com/spring-projects/spring-batch/pull/5530)（コメントではドラフトPRとして紹介）のdiffに基づく内容です。このdiffがそのままマージされたかは、入力情報からは分かりません。

| 対象 | 修正前 | 修正後 |
|---|---|---|
| スキャン移行のログ（`writeChunk`） | `INFO`、`Retry exhausted, entering scan mode for next transaction`、例外あり | `DEBUG`、`Skipped item encountered, entering scan mode for next transaction`、例外なし |
| スキャンへ移行するロールバック | `ERROR` `Rolling back chunk transaction` が出る | この `ERROR` は出ない |
| スキャンへ移行しない失敗（スキャン中の試行自体の失敗など） | `ERROR` が出る | 引き続き `ERROR` が出る |

- ロールバックのログは、`logger.error(...)` の呼び出しを、スキャンへ移行する場合の `return` より後ろへ移動しています。順次処理と並行処理の両方が対象です。
- `ChunkOrientedStepScanModeChunkListenerTests` にテストが1件追加されています。ステップが完了し、`Rolling back chunk transaction` の `ERROR` と `Retry exhausted` のメッセージが出ないことを確認します。

### Issueの内容とdiffの差異

明確な矛盾はありませんが、次の点に注意してください。

- Issueが主に問題にしているのはリトライ未設定の場合です。一方、diffで変更した `writeChunk` の分岐条件は、リトライ設定の有無を区別しません。そのため、リトライを設定して使い切った場合も同じ `DEBUG` ログになり、この箇所では例外が出力されなくなると考えられます。
- Issueは、従来との違いがリファレンスドキュメントやマイグレーションガイドに記載されていないと指摘していますが、diffに文書の変更はありません。
- 関連ログがすべて消えるわけではありません。`Rollback complete, scan will execute in next transaction` の `INFO` は、diff適用後も残ります。
- 追加されたテストは、新しい `DEBUG` ログの出力、例外が添付されないこと、`SkipListener` が1回だけ呼ばれることは検証していません。

### 利用者への影響

このdiffの内容が取り込まれた場合、次の点を確認するとよいでしょう。

- `Retry exhausted` という文言を監視やログ検索の条件にしていると、ヒットしなくなります。
- スキャンへの移行を追いたい場合は、`org.springframework.batch.core.step.item.ChunkOrientedStep` のログレベルを `DEBUG` にする必要があります。
- スキップの原因となった例外を記録に残したい場合は、`SkipListener` での記録を検討してください。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: `6.0.5` で報告されています（Spring Boot `4.1.1`）。このバージョンで初めて混入したかは、入力情報からは分かりません。
- **バグが発生したコミット**: 入力情報からは特定できません。

修正のマイルストーンは `6.1.0-RC1` です。また `for: backport-to-6.0.x` ラベルが付いているため、6.0系にもバックポートされる想定と考えられます（対象の版は不明です）。
