*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 16:35:41に生成されました。*

# ジョブの並列実行時にMongoSequenceIncrementerでTransientTransactionErrorが発生する

## 課題概要

MongoDB を `JobRepository` に使い、`MongoTransactionManager` によるトランザクション管理のもとで複数のジョブを並列実行すると、ID の採番時にトランザクションエラーが発生し、ジョブが失敗するバグです。過去の課題 [#4960](https://github.com/spring-projects/spring-batch/issues/4960) が完全には解決していなかったものとして報告されました（元の issue: [#5507](https://github.com/spring-projects/spring-batch/issues/5507)）。

発生するエラーの要点は次のとおりです。

```
MongoCommandException: Command execution failed on MongoDB server with error 251 (NoSuchTransaction):
'Transaction with { txnNumber: 2 } has been aborted.'
errorLabels: ["TransientTransactionError"]
```

**用語の補足**

- **`MongoSequenceIncrementer`**: ジョブインスタンスやステップ実行などの ID を採番するクラスです。RDB のシーケンスの代わりに、MongoDB 上のカウンター用ドキュメントを 1 ずつ加算して値を得ます。
- **セッション**: MongoDB で一連の操作をまとめる単位で、トランザクションはセッションに紐づいて実行されます。
- **`NoSuchTransaction` / `TransientTransactionError`**: 前者は、指定したトランザクションがサーバー側ですでにアボートされているなどして存在しないことを示すエラーです。後者は一時的なトランザクションエラーを示すラベルで、対処するにはトランザクション全体を最初からやり直す必要があります。
- **`findOneAndUpdate`**: ドキュメントの検索と更新を一度に行う MongoDB の操作です。単一ドキュメントに対しては、トランザクションの有無にかかわらずアトミックに実行されます。

**業務への影響**

MongoDB の `JobRepository` と `MongoTransactionManager` を使い、ジョブを並列実行している環境が該当します。該当する場合は、修正版（v6.0.6 / v6.1.0）が提供され次第更新し、それまでは後述する報告者の回避策を検討してください。

- ジョブインスタンスの作成時だけでなく、ジョブの途中でステップを作成するとき（`MongoStepExecutionDao#createStepExecution()`）にも発生します。この場合、ジョブは `JobExecutionException` で異常終了します。
- コメントでは、2 つのジョブを並列実行すると確実に発生し、本番環境で深刻な問題になっているという利用者の報告もあります。
- 報告者は `ResourcelessTransactionManager` を使って回避しています。これは実際のデータベーストランザクションを開始しないトランザクションマネージャーなので、採番が MongoDB のトランザクションに含まれず、この競合によるアボートを避けられます。その代わり、ジョブのメタデータ更新はトランザクションで保護されなくなります。ただし、`MongoDefaultBatchConfiguration` を使う構成では `MongoTransactionManager` 型が要求されるため、簡単には差し替えられず、設定クラス相当のコードを複製する必要があります。

なお、報告者は自動設定を分割する案にも触れていますが、これは別の議論とされ、[#5508](https://github.com/spring-projects/spring-batch/issues/5508) が案内されています。

## 原因

ID の採番が、`createJobInstance()` などを囲むトランザクションの**内側**で実行されていることが原因です。メンテナーの調査によると、次の流れで失敗します。

1. 並列に動く 2 つのトランザクションが、同じカウンタードキュメントを更新しようとして競合する。
2. MongoDB は、競合した更新だけを失敗させるのではなく、一方のトランザクション全体をサーバー側でアボートする。
3. `MongoSequenceIncrementer` は `RetryTemplate` で `findOneAndUpdate` を再試行するが、使うセッションとトランザクションは同じままである。
4. そのトランザクションはすでに存在しないため、何度再試行しても `NoSuchTransaction` で失敗する。

```plantuml
@startuml
participant "ジョブA" as A
participant "ジョブB" as B
participant "MongoSequenceIncrementer" as Inc
database "MongoDB" as DB

A -> DB : トランザクションA 開始
B -> DB : トランザクションB 開始
A -> Inc : nextLongValue()
Inc -> DB : findOneAndUpdate（トランザクションA内）
B -> Inc : nextLongValue()
Inc -> DB : findOneAndUpdate（トランザクションB内）
note over DB : 同じカウンタードキュメントで競合
DB -> DB : トランザクションB全体をアボート
DB --> Inc : エラー
loop RetryTemplate による再試行
  Inc -> DB : findOneAndUpdate（同じセッション）
  DB --> Inc : NoSuchTransaction
end
Inc --> B : 例外
note over B : ジョブが失敗
@enduml
```

※ どちらのトランザクションがアボートされるかは状況によります。図は B がアボートされた場合の例です。

回復するには、**新しいセッションでトランザクション全体**をやり直す必要がありますが、`MongoSequenceIncrementer` が再試行するのは採番処理だけです。

## 対応方針

### issue で示された方針

メンテナーは、**採番の呼び出し中だけ、進行中のトランザクションを一時停止する**ことを提案しています。一時停止とは、Spring が現在のトランザクションをスレッドから一時的に切り離し、採番が終わったら元に戻すことです。伝播設定の `NOT_SUPPORTED` と同じ考え方です（実際の修正でこの設定が使われたかは確認できていません）。`findOneAndUpdate` は単体でアトミックなので、採番を独自のトランザクションで包む必要もないとしています。

| 観点 | 現状 | 提案 |
|---|---|---|
| 採番の実行場所 | 呼び出し元のトランザクション内 | トランザクションの外（一時停止中） |
| 競合の影響範囲 | トランザクション全体がアボートされる | カウンタードキュメント単体の更新に留まる |

Spring Framework の `MySQLMaxValueIncrementer` にも似た仕組みがあります。`setUseNewConnection(boolean)` のデフォルトが `true` で、採番を独立した別トランザクションで行います。採番を呼び出し元のトランザクションから切り離す点は同じですが、MongoDB では別トランザクションも不要という点が異なります。

**利用時の注意点**: 提案の方式では、採番後に呼び出し元の処理が失敗しても番号は戻らないため、ID に欠番が生じることがあります。メンテナーは、これは JDBC のシーケンスと同様の標準的な動作であり、リグレッションではないと説明しています。ジョブ実行 ID などが連番であることを前提にした独自の集計や監視がある場合は、確認しておくとよいでしょう。

### 参照した PR と issue の内容の違い

参照した PR の diff は [PR [#5031](https://github.com/spring-projects/spring-batch/issues/5031)](https://github.com/spring-projects/spring-batch/pull/5031) のものですが、**issue で提案された修正とは内容が一致しません**。

PR [#5031](https://github.com/spring-projects/spring-batch/issues/5031) は、MongoDB のコレクション名のプレフィックス（デフォルトは `BATCH_`）を変更可能にする機能追加です。`MongoSequenceIncrementer` の採番を再試行する構造は変わっておらず、確認できる範囲の diff にトランザクションを一時停止する処理は見当たりません。ただし、diff は途中で切れているため、以降の内容は不明です。

（プレフィックス対応の変更対象: `EnableMongoJobRepository`、`BatchRegistrar`、`MongoDefaultBatchConfiguration`、`AbstractMongoBatchMetadataDao`、`MongoJobInstanceDao`、`MongoJobExecutionDao`、`MongoStepExecutionDao`、`MongoExecutionContextDao`、`MongoJobExplorerFactoryBean`、`MongoJobRepositoryFactoryBean`）

そのため、本バグが実際にどのような実装で修正されたかは、issue と参照した PR からは確認できません。

### 提供予定のバージョン

修正は v6.0.6 と、それに続く v6.1.0 で提供される予定です（この issue のマイルストーンは 6.1.0-M2）。コメント時点（2026-09-04）でリリース日は未定で、最新情報は [Spring リリースカレンダー](https://spring.io/projects#release-calendar)で確認できます。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 6.0.4（報告者の環境）
  - あわせて報告された環境: Spring Boot Batch 4.1.0、MongoDB 8.0.4（ReplicaSet 構成、Testcontainers を使用）
  - 最初に影響を受けたバージョンは issue と参照した PR からは特定できません。コメントには「Spring Batch 6 に切り替えて以来、はるかに頻繁に発生する」という報告がありますが、混入時期を示すものではありません。
- **バグが発生したコミット**: issue と参照した PR に該当コミットの情報がなく、特定できないため、リンクは記載していません。
