*このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.6)によって2026年12月27日 19:23:28に生成されました。*

# チャンクトランザクションがコミットされない場合にChunkOrientedStepがステップ実行を復元しない

## 課題概要

Issue [#5594](https://github.com/spring-projects/spring-batch/issues/5594) は、`ChunkOrientedStep` でチャンクのトランザクションがコミットされなかったときに、DBはロールバックされるのに、メモリ上の `StepExecution` は更新後の値のまま残るバグです。ロールバックが確認されているのにジョブが `FAILED` ではなく `UNKNOWN` になり、通常の再起動ができなくなります。

`ChunkOrientedStep` は、チャンク指向処理を行う Spring Batch 6 のネイティブ実装です。影響は、ステップの書き方によって異なります。

| 書き方 | 使われるエンジン | 同じ失敗を起こしたときの結果 |
|---|---|---|
| `chunk(1).transactionManager(transactionManager)` | ネイティブ（`ChunkOrientedStep`） | `UNKNOWN` になり、再起動できない |
| `chunk(1, transactionManager)` | 互換性用のチャンクエンジン（従来の書き方向け） | `FAILED` になり、正常に再起動できる |

issue の再現手順では、チャンク処理とメタデータ更新が成功した後、`TransactionSynchronization` の `beforeCommit` で `IllegalStateException` をスローします。

- **`TransactionSynchronization`**: Spring のトランザクションの節目に処理を差し込む仕組みです。`beforeCommit` はコミット直前、`afterCompletion` は完了後（コミット、ロールバック、結果不明のいずれか）に呼ばれます。
- **`StepExecution` のバージョン**: メタデータの楽観ロックに使われます。更新時にメモリ上の値と DB の値が食い違うと、`OptimisticLockingFailureException` になります。
- **`FAILED` と `UNKNOWN`**: `FAILED` は失敗が確定した状態で、再起動できます。`UNKNOWN` は結果を確定できない状態を表し、通常の再起動はブロックされます。例: コミットの応答が失われ、DBに反映されたかアプリから分からない場合。

`beforeCommit` の例外は一例です。ストリーム更新（`ItemStream#update`）の失敗など、メタデータ更新の開始後にロールバックする場合も対象です。

この問題は、6.0.5 と JDBC の `JobRepository`（業務データと同じトランザクションマネージャー）で報告されています。再現には、[スタンドアロンの再現プログラム](https://github.com/AndreaBosmanWork/spring-batch/tree/reproduce/chunk-rollback/spring-batch-rollback-reproducer)が公開されています。

[#5199](https://github.com/spring-projects/spring-batch/issues/5199) と [#5182](https://github.com/spring-projects/spring-batch/issues/5182) は 6.0.2 で解決済みですが、今回は別の不具合なので 6.0.5 でも起きます。

## 原因

トランザクションがロールバックされると DB 上のメタデータは戻りますが、メモリ上の `StepExecution` は戻りません。そのため、最後のメタデータ保存が次のエラーで失敗します。

```text
org.springframework.dao.OptimisticLockingFailureException:
Attempt to update step execution id=1 with wrong version (3), where current version is 2
```

### 障害の流れ（`beforeCommit` の再現例）

```plantuml
@startuml
participant "ChunkOrientedStep" as Step
participant "StepExecution\n(メモリ)" as Mem
participant "トランザクション" as Tx
database "DB" as DB

note over Mem, DB : 1件目はコミット済み（DBのバージョンは2）
Step -> Tx : 2回目のチャンクを開始
Step -> DB : 業務データを書き込む
Step -> DB : メタデータを更新
Step -> Mem : バージョンが3に進む
Tx -> Tx : beforeCommit で\nIllegalStateException
Tx -> DB : ロールバック
note over DB : バージョンは2に戻る
note over Mem : バージョンは3のまま
Step -> DB : 失敗した状態を保存（バージョン3）
DB --> Step : OptimisticLockingFailureException
note over Step : ジョブは UNKNOWN になり\n通常の再起動ができない
@enduml
```

## 対応方針

修正案は、`TaskletStep` が持つロールバック時の復元処理と同じ考え方です（[修正ブランチ](https://github.com/AndreaBosmanWork/spring-batch/tree/fix/chunk-rollback-metadata)）。

- 状態を元に戻す
- 読み取り件数とスキップ件数は残す
- 結果不明なら再起動させない

この方針の修正は PR [#5595](https://github.com/spring-projects/spring-batch/pull/5595) で示されています。

### 変更内容

各チャンクの開始時に `StepExecution` の状態を控えておき、トランザクションの結果に応じて次のように扱います。

| トランザクションの結果 | 扱い |
|---|---|
| ロールバック確定（メタデータ更新の開始後） | 退避した状態を復元し、ロールバック件数を加算する |
| ロールバック確定（メタデータ更新の開始前） | 復元は不要（バージョンがまだ進んでいないため、今回の食い違いは起きない） |
| 結果不明（`STATUS_UNKNOWN`） | ステータスを `UNKNOWN` に引き上げ、`setTerminateOnly()` で終了を指示する |

- **復元する項目**: バージョン、書き込み件数、フィルター件数、コミット件数、`ExecutionContext`
- **復元せず保持する項目**: 読み取り件数、スキップ件数

### テスト

新規の `ChunkOrientedStepRollbackTests` は、逐次・並行の両方で、ロールバック確定なら `FAILED` になり再起動で完了することを確認しています。また、コミット結果が不明なら `UNKNOWN` のまま `JobRestartException` で再起動できないことも確認しています。

### 利用者への影響

修正により、ロールバックが確定した失敗は、最後にコミットされたチェックポイントから再起動できるようになります。一方、**コミット結果が不明な場合は、修正後も `UNKNOWN` のままで再起動できません**。この場合は、業務データがコミットされたかを確認してから対応を判断する必要があります。

ロールバックしても読み取り件数とスキップ件数は戻らないため、失敗した実行では書き込み件数などと合わないことがあります。

- **該当するステップ**: `chunk(n).transactionManager(...)` を使うステップが該当するので、自分のコードを確認してください。
- **修正バージョン**: 修正のマイルストーンは 6.1.0-RC1 です。6.0.x はバックポート対象ラベルがあるものの、収録バージョンは入力情報からは不明です。
- **書き方による違い**: issue の再現条件では、`chunk(n, transactionManager)` だと `FAILED` になり再起動できました（恒久対策や推奨の回避策とは限りません）。
- **過去の実行**: 差分は実行中の復元処理を追加するものなので、すでに `UNKNOWN` になった過去の実行は自動では直りません。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 6.0.5 と、main ブランチの 6.1.0-SNAPSHOT で再現が報告されています。最初に発生したバージョンは、入力情報からは特定できません。
- **バグが発生したコミット**: 混入コミットは不明です（main では [`de91ffc`](https://github.com/spring-projects/spring-batch/commit/de91ffcaccf887c32f86b683d9430ff2329e4818) 時点で再現）。

issue のマイルストーンは 6.1.0-RC1 で、6.0.x へのバックポート対象を示すラベル（`for: backport-to-6.0.x`）も付いています。
