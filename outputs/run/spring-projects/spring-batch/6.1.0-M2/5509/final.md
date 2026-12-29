*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 16:28:02に生成されました。*

# ChunkOrientedStepでロールバックされたチャンクが書き込み済みとしてカウントされ、ステップがCOMPLETEDになる（OptimisticLockExceptionのフォールトトレラントなリトライ）

## 課題概要

フォールトトレラントな `ChunkOrientedStep` で、**チャンクのトランザクションがロールバックされたのに、ステップが `COMPLETED` で終了し、件数も「書き込み成功」として記録される**というバグです（[#5509](https://github.com/spring-projects/spring-batch/issues/5509)、修正は [PR [#5697](https://github.com/spring-projects/spring-batch/issues/5697)](https://github.com/spring-projects/spring-batch/pull/5697)）。例外もステータス異常も出ないため、メタデータを見ているだけではデータの欠落に気づけません。

報告者は、Spring Batch 5から6への移行中にこの問題に遭遇しました。報告された構成は次のとおりです。

- `.faultTolerant().retry(OptimisticLockException.class).retryLimit(3)` を設定したチャンク指向ステップ
- `JpaTransactionManager` を使用
- `ItemWriter` の中でエンティティを変更し、フラッシュする
- 読み取りからフラッシュまでの間に、別のトランザクションが同じ行を更新する

**報告された結果と、本来期待される状態**

| 項目 | 報告された値 | 期待される状態（報告者の要望） |
|---|---|---|
| status | `COMPLETED` | ロールバックされたチャンクがあるなら `COMPLETED` で終了しない |
| `writeCount` | 1 | 破棄された書き込みを数えない |
| `commitCount` | 1 | （個別の言及なし） |
| `rollbackCount` | 0 | ロールバックの分だけ増える |
| DBの値 | 変更なし | 件数と実際のデータが一致する |

**用語の補足**

- **フラッシュ**: 永続化コンテキスト（メモリ上のエンティティの状態）の変更を、SQLとしてDBへ送る処理です。コミットとは別の操作です。
- **`@Version` による楽観的ロック**: 更新時にバージョン列を照合し、他者が先に更新していれば `OptimisticLockException` で競合を知らせる仕組みです。
- **rollback-only**: 「このトランザクションはもうコミットできない」という印です。一度付くと、後続の処理が成功しても最後はロールバックされます。
- **チャンクスキャン**: チャンクの書き込みに失敗したとき、アイテムを個別に処理し直して、原因のアイテムを特定・スキップする仕組みです。

報告者によると、5.xの `TaskletStep`／`FaultTolerantChunkProcessor`（現在は非推奨）では、同じ設定で回復できていました。失敗したチャンクをロールバックし、新しいトランザクションで再実行していたためです。6.0で「同じトランザクション内でのリトライ」に変わったことは、リファレンスにも移行ガイドにも記載がなかったと指摘しています。

## 原因

書き込みのリトライが、**失敗したトランザクションの中でそのまま**行われていたことが原因です。

1. 1回目のフラッシュが `OptimisticLockException` で失敗し、トランザクションがrollback-onlyになります。
2. 同じトランザクション内で `ItemWriter` が再度呼ばれます。Hibernateのメモリ上の状態はすでに更新後のものになっているため、2回目のフラッシュは例外なしで終わります。
3. 例外が出ないので `ChunkOrientedStep` は書き込み成功と誤認し、`writeCount` と `commitCount` を加算します。リトライ回数を使い切った扱いにならず、スキップもチャンクスキャンも始まりません。
4. `doExecute` が `isRollbackOnly()` を検知し、例外を出さずにロールバックして次へ進みます。通常、JPA側が付けたrollback-onlyに気づかずコミットしようとすると、`UnexpectedRollbackException`（コミットしようとしたのに実際はロールバックされたことを知らせる例外）が発生します。ここではSpring Batch自身がロールバックを指示するため、この例外も発生しません。

**図1: 修正前の流れ（issueの報告内容）**

```plantuml
@startuml
participant "ChunkOrientedStep" as Step
participant "ItemWriter" as Writer
participant "Hibernate" as Hib
participant "トランザクション" as Tx
database "DB" as DB

Step -> Tx : 開始
Step -> Writer : write()（1回目）
Writer -> Hib : flush()
Hib -> DB : UPDATE（バージョン不一致）
Hib -> Tx : rollback-only に設定
Hib --> Writer : OptimisticLockException
Writer --> Step : 例外

note over Step, Tx : 同じトランザクション内でリトライ
Step -> Writer : write()（2回目）
Writer -> Hib : flush()
note right of Hib : メモリ上は更新済みのため\n例外が発生しない
Hib --> Writer : 正常終了
Writer --> Step : 正常終了
Step -> Step : writeCount / commitCount を加算
Step -> Tx : isRollbackOnly() を検知しロールバック
Tx -> DB : ロールバック
Step -> Step : COMPLETED で終了
@enduml
```

メンテナーのfmbenhassineは、この課題は `hibernate.jdbc.batch_size` が有効な場合にのみ発生するとコメントしています。`hibernate.jdbc.batch_size` は、複数のSQLをまとめてDBへ送るHibernateの設定で、Spring Batchのチャンクサイズとは別物です。無効であれば、すべてのリトライで `OptimisticLockException` が発生し続け、ステップは期待どおり失敗するとのことです。

## 対応方針

メンテナーは、Hibernate側の挙動が関わるとしつつも、Spring Batch側で修正する方針を示しました。PRの差分では、`ChunkOrientedStep` の書き込みリトライを、**失敗したトランザクションをロールバックし、新しいトランザクションでチャンクを書き直す方式**に変更しています。

### 主な変更内容

- **リトライをトランザクションの外側へ移動**: `ChunkOrientedStep` に `processNextChunkWithRetry` を追加し、1回の試行ごとに独立したトランザクションを使うようにしました。`doWrite` は `ItemWriter` を1回呼ぶだけになっています。
- **リトライ対象を書き込み失敗に限定**: 内部クラス `ChunkWriteRetryPolicy` が、設定済みのリトライポリシーに「書き込みの失敗であること」という条件を加えます。たとえば `afterWrite` リスナーの失敗では、書き込みをリトライしません。
- **アイテムは読み直さない**: 失敗した試行のアイテムを保持し、次の試行で使います。`ItemProcessor` は再実行されますが、`processorNonTransactional()` を指定していれば、前回の処理結果を再利用します。
- **リトライ回数を使い切った後の分岐**: 例外がスキップ可能ならチャンクスキャンへ移り、そうでなければステップが失敗します。
- **ドキュメントの追記**: `retry-logic.adoc` に「Retry and Transactions」節を追加し、上記の動作を説明しています。読み取りと `ItemProcessor` の失敗は、現在のトランザクション内でリトライされることも明記されました。

**図2: 修正後の書き込み失敗時の流れ**

```plantuml
@startuml
start
:アイテムを読み取り・処理;
repeat
  :チャンクを書き込み;
  if (書き込みに失敗?) then (いいえ)
    :コミット;
    stop
  else (はい)
    :トランザクションをロールバック\n(rollbackCount を加算);
  endif
  backward :新しいトランザクションを開始\n保持したアイテムを必要に応じて再処理;
repeat while (リトライ可能?) is (はい) not (いいえ)
if (スキップ可能な例外?) then (はい)
  :チャンクスキャンへ移行;
else (いいえ)
  :ステップが FAILED で終了;
endif
stop
@enduml
```

※ `ItemWriter` が例外を握りつぶした場合の流れは、図では省略しています（下のテスト表を参照）。

**修正前後の比較**

表の「修正前」は、PR #5697適用前の、同じトランザクション内でリトライする方式を指します。報告された6.0.5ではステップが `COMPLETED` になりますが、PR直前のコードには、暗黙のロールバックを検知して `FAILED` にする処理がすでに入っています。

| 観点 | 修正前 | 修正後 |
|---|---|---|
| 書き込みリトライの単位 | 同じトランザクション内で `ItemWriter` だけを再実行 | 新しいトランザクションでチャンクを再実行 |
| 失敗した試行 | トランザクションが継続する | 試行ごとにロールバックされる |
| `ItemProcessor` | 書き込みリトライでは再実行されない | 再実行される（非トランザクショナル指定時を除く） |
| `rollbackCount` | リトライ中の失敗は反映されない | 失敗した試行ごとに増える |

**JPAの統合テストで確認されている結果**

| ケース | status | `writeCount` | DBの値 |
|---|---|---|---|
| 1回目のフラッシュが失敗し、リトライする | `COMPLETED`（`commitCount`=1、`rollbackCount`=1） | 1 | 更新される |
| `ItemWriter` がフラッシュの例外を握りつぶす | `FAILED` | 0 | 変更なし |

### issue本文とdiffの違い

- **修正前の挙動**: PR直前のコードで `FAILED` になることは、diffの変更前のテストの期待値と、変更前のコードにある `SilentlyRolledBackException` から分かります。このため、「検知して失敗させる」対応が先に入っており、このPRはそれを「リトライで回復できる」形に進めたものと推測されます。先行する修正のPRやリリース版は、入力情報からは特定できません。
- **期待動作と修正内容**: 報告者の最低限の要望は、チャンクを失敗として扱い、件数を正しくすることでした。diffはさらに、新しいトランザクションでの再実行による回復まで実現しており、報告者が説明する5.xの挙動に近づいています。
- **発生条件**: 報告者は「リトライやHibernate固有の問題ではなく、例外が出ないままrollback-onlyになる経路すべてで起こる」と述べ、メンテナーは「`hibernate.jdbc.batch_size` が有効な場合のみ」と述べています。前者は問題の経路全般、後者は提供された再現テストについての説明と読めますが、これは解釈です。

### 利用者への影響と確認ポイント

`.faultTolerant()` でリトライを設定し、`ItemWriter` の失敗をリトライしているステップが対象です。この修正を含むバージョン（マイルストーンは6.1.0-M2。6.0.xへのバックポートはラベルのみで、反映状況は未確認）へ上げる際は、現在のジョブへの影響も含めて、次の点を確認してください。

- **現在のジョブが該当するか**: 「`ChunkOrientedStep` でリトライを設定している」「`ItemWriter` 内でJPAのフラッシュを行う」「`hibernate.jdbc.batch_size` が有効」の3点を満たす場合、データが欠落している可能性があります。`COMPLETED` や `writeCount` だけで判断せず、DBの実データと突き合わせてください。なお、`hibernate.jdbc.batch_size` の条件はメンテナーの説明によるもので、報告者は `ItemWriter` が例外を握りつぶす場合なども該当すると述べています。
- **JPA以外への影響**: JDBCなどで書き込む場合も、修正前は同じトランザクション内で再実行するため、途中まで書いて失敗した分が残り、リトライ成功時に一緒にコミットされる可能性がありました。修正後は、成功した試行の分だけがコミットされます。
- **`ItemProcessor` を再実行しても問題ないか**: 外部API呼び出しや採番などの副作用があると、書き込みリトライのたびに繰り返されます。避けたい場合は `processorNonTransactional()` を検討します。
- **`rollbackCount` の監視条件**: リトライで回復して `COMPLETED` になったステップでも、1以上になります。「0以外なら異常」とする監視は見直しが必要です。
- **`ItemWriter` で例外を握りつぶしていないか**: トランザクションがrollback-onlyになっていれば、リトライされずにステップが失敗します。例外はそのままスローし、リトライやスキップの設定に任せるのが安全です。

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: 6.0.5（報告者の環境）
  - 併用環境: Spring Framework 7.0.8、Hibernate ORM 7.4.5.Final、Java 25
  - 他の6.0.xで発生するかどうかは、入力情報に明記されていません。
- **バグが発生したコミット**: issueとdiffに記載がなく、特定できないためリンクは掲載していません。6.0でリトライ方式が変わったという報告者の説明から、その変更に起因すると推測されます。
