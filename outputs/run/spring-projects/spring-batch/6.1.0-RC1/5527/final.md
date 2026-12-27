*このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.6)によって2026年12月27日 19:14:53に生成されました。*

# リトライなしのスキャンモードにおける誤解を招くログ

## 課題概要

対象Issue: [#5527](https://github.com/spring-projects/spring-batch/issues/5527)（リトライなしのスキャンモードにおける誤解を招くログ）

`ChunkOrientedStep` で、スキップ可能な例外が想定どおりにスキップされ、ジョブが `COMPLETED` で終わる場合でも、障害が起きたように見えるログが出るという課題です。

**スキャンモードとは**: チャンクの書き込みが失敗したときに、いったんロールバックし、次のトランザクション以降で1アイテムずつ処理し直して、スキップすべきアイテムを特定する動作です。

発生する条件は次のとおりです。

- `ChunkOrientedStep` がフォールトトレラント（`.faultTolerant()` を指定）である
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

リトライを設定していないのに `Retry exhausted`（リトライ枯渇）や `RetryException` が現れるのは、デフォルトのリトライポリシーが「リトライ0回」として動くためです。この構成では書き込みがリトライの仕組みを通して実行されるため、リトライ0回でも失敗は `RetryException` に包まれます。実際の意味は「書き込みが失敗し、スキップポリシーがその例外を受け入れた」ということだけです。

非推奨のチャンクビルダーで定義したステップ（内部では `TaskletStep` と `FaultTolerantChunkProcessor` が動く）では、スキャンモードに切り替わるときのログは例外引数なしの `DEBUG` ログで、通常の本番設定ではほぼ見えません。そのため、次のような影響が考えられます。

- `ERROR` を検知するログ監視で、正常なスキップが障害として通知される可能性がある
- 非推奨のチャンクビルダーから `ChunkOrientedStep` へ移行すると、同じ処理なのにスタックトレースが出るようになり、戸惑う可能性がある

再現用プロジェクトは [spring-batch-skip-logging-reproducer.zip](https://github.com/user-attachments/files/31918730/spring-batch-skip-logging-reproducer.zip) としてIssueに添付されています。

## 原因

`ChunkOrientedStep` のログ出力に、次の2つの問題がありました。

1. **スキャンへ切り替えるときのログ**: 例外が `RetryException` で、その原因がスキップ可能な場合、実際のリトライ設定に関係なく、`Retry exhausted, ...` を `INFO` で例外付きで出力していました。
2. **ロールバック時の `ERROR`**: スキャンに進む想定内のロールバックかを判定する前に `ERROR` を出していました（順次・並行処理の両方）。

## 対応方針

メンテナーは妥当な課題だと認めています。v5と挙動が違うためログレベルを見直し、次のリリースで修正する予定です。

以下は、[PR [#5530](https://github.com/spring-projects/spring-batch/issues/5530)](https://github.com/spring-projects/spring-batch/pull/5530)（コメントではドラフトPRとして紹介）のdiffに基づく内容です。このdiffがそのままマージされたかは、IssueとPRの情報からは分かりません。

| 対象 | 修正前 | 修正後 |
|---|---|---|
| スキャン移行のログ | `INFO`、`Retry exhausted, entering scan mode for next transaction`、例外あり | `DEBUG`、`Skipped item encountered, entering scan mode for next transaction`、例外なし |
| スキャンへ移行するロールバック | `ERROR` `Rolling back chunk transaction` が出る | この `ERROR` は出ない |
| スキャンに進めない失敗（例: スキャンで1アイテムずつ処理している途中に、スキップで処理できない失敗が起きた） | `ERROR` が出る | 引き続き `ERROR` が出る |

### 利用者への影響

このdiffの内容が取り込まれた場合、次の点を確認するとよいでしょう。

- diffの変更はログ出力（とテスト）だけで、スキップやロールバックの動作は変わりません。
- `Retry exhausted` という文言を監視やログ検索の条件にしていると、ヒットしなくなります。スキャンへ移行するときの `ERROR` `Rolling back chunk transaction` も出なくなるため、これらを条件にした監視・アラート・件数集計を見直してください。
- スキャンへの移行を追いたい場合は、`org.springframework.batch.core.step.item.ChunkOrientedStep` のログレベルを `DEBUG` にする必要があります。
- リトライを設定して使い切った場合も同じ `DEBUG` ログになり、この箇所では例外が出力されなくなると考えられます。スキップの原因となった例外を記録に残したい場合は、`SkipListener` などでの記録を検討してください。
- `Rollback complete, scan will execute in next transaction` の `INFO` は、diff適用後も残ります。
- Issueは従来との違いがリファレンスドキュメントやマイグレーションガイドに記載されていないと指摘していますが、diffに文書の変更はありません。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: `6.0.5` で報告されています（Spring Boot `4.1.1`）。このバージョンで初めて混入したかは、IssueとPRの情報からは分かりません。
- **バグが発生したコミット**: IssueとPRの情報からは特定できません。

修正のマイルストーンは `6.1.0-RC1` です。`for: backport-to-6.0.x` ラベルがあるため、6.0系にも修正が入る見込みです（どの版かは未確認です）。
