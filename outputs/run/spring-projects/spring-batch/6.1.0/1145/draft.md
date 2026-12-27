## 課題概要

チャンク形式の Step で、アイテムの処理中に `ExecutionContext` を更新し、その後に例外が発生すると、業務データはロールバックされるのに `ExecutionContext` は更新されたまま残る、というバグです（[#1145](https://github.com/spring-projects/spring-batch/issues/1145)、元の起票は [BATCH-2457](https://jira.spring.io/browse/BATCH-2457?redirect=false)）。

**用語の補足**

- **Step の `ExecutionContext`**: Step の実行状態をキーと値で保持する領域です。`JobRepository` を通じて永続化され、再起動時に「どこまで処理したか」を引き継ぐ用途などに使います。
- **`StepExecution`**: Step の1回の実行を表すオブジェクトです。ステータスや read-count / write-count などの件数を持ち、`ExecutionContext` もここから参照します。

ロールバック後の状態を、期待と実際で比べると次のとおりです。

| 対象 | 期待される状態 | 実際の状態 |
|---|---|---|
| 業務データ（DB） | ロールバックされる | ロールバックされる |
| `ExecutionContext` | ロールバックされる | 更新されたまま残る |
| read-count / write-count | ロールバックされる（issue では「同様の問題」と報告） | 更新されたまま残る |

```plantuml
@startuml
title issue で報告された問題の流れ
participant "Step" as Step
participant "アイテム処理" as Item
participant "ExecutionContext" as EC
database "業務DB" as DB

Step -> DB : トランザクション開始
Step -> Item : チャンクを処理
Item -> EC : 処理済みアイテムの情報を格納
Item -> DB : 業務データを更新（未コミット）
Item --> Step : 例外をスロー
Step -> DB : ロールバック
note over DB : 更新前の状態に戻る
note over EC : 更新後の値が残る\n（DB と不整合）
@enduml
```

**業務への影響**

影響を受けるのは、処理済みアイテムに関する情報を `ExecutionContext` に格納しているバッチです。DB にコミットされていないアイテムが、コンテキスト上では「処理済み」に見えてしまいます。issue には書かれていませんが、起こり得る例としては、この値を再起動時の開始位置の判断に使っている場合に、未コミットのアイテムを読み飛ばすことが考えられます。

## 原因

issue から分かるのは、トランザクションのロールバックが `ExecutionContext` や件数に反映されない、という現象までです。根本原因は issue に明記されていません。`ExecutionContext` はメモリ上のオブジェクトであり、DB のロールバックだけでは値が戻らないため、フレームワーク側で明示的に復元しない限り不整合が残る、と解釈できます。

diff からは、修正前の `TaskletStep`（内部クラス `ChunkTransactionCallback`）にも、次のような復元の仕組みがあったことが読み取れます。

- `doInTransaction()` の開始時に、`StepExecution` の内容を `oldVersion` に退避する
- コミット失敗時に step execution が更新済みであれば、`afterCompletion()` で `copy()` を使って `oldVersion` の内容に戻す
- `copy()` は件数に加えて、version（楽観ロックに使われるバージョン番号）と `ExecutionContext` もまとめてコピーする

この仕組みのどこが issue の現象につながったのかは、issue にも diff にも説明がありません。

## 対応方針

### issue の要望

ロールバック時に、`ExecutionContext` も元の状態に戻ることが期待されています。read-count / write-count についても同様の問題が指摘されています。

### diff（PR #591）の変更内容

参照されている [PR #591](https://github.com/spring-projects/spring-batch/pull/591) では、`TaskletStep` の状態の退避・復元方法を見直しています。

| 観点 | 修正前 | 修正後 |
|---|---|---|
| `ExecutionContext` の退避 | `oldVersion` の一部として退避 | 処理開始時に `oldExecutionContext` へ個別に退避 |
| `ExecutionContext` の復元 | `copy()` の中で復元 | `afterCompletion()` で `setExecutionContext(oldExecutionContext)` を呼んで復元 |
| 最新状態の取り込み | なし | contribution の適用前に `JobRepository` から最新の `StepExecution` を取得し、version が異なれば件数を反映 |
| `oldVersion` を退避する時点 | `doInTransaction()` の開始時 | 上記の取り込み後、contribution を適用する直前 |
| `copy()` の対象 | version、write / filter / commit の各件数、`ExecutionContext` | write / filter / commit の各件数のみ |
| トランザクションの状態が不明な場合 | `UNKNOWN` に更新し、`setTerminateOnly()` を呼ぶ | `UNKNOWN` への更新のみ（`setTerminateOnly()` を削除。理由の説明はなし） |

contribution（`StepContribution`）とは、チャンクごとの件数などを一時的に集計し、後から `StepExecution` に加算するためのオブジェクトです。最新の状態に加算し、失敗時には直前の状態へ戻すことで、複数スレッドで動く場合でも件数のずれを防ぐ狙いと考えられます。

```plantuml
@startuml
title 修正後：step execution 更新済みでコミットに失敗した場合
participant "TaskletStep" as TS
participant "StepExecution\n（メモリ上）" as SE
participant "JobRepository" as JR

TS -> TS : ExecutionContext を\noldExecutionContext に退避
TS -> TS : チャンクを処理
TS -> JR : 最新の StepExecution を取得
JR --> TS : lastStepExecution
opt version が異なる
  TS -> SE : write / filter / commit 件数を反映
end
TS -> TS : 件数を oldVersion に退避
TS -> SE : contribution を適用
TS ->x TS : コミット失敗
TS -> SE : oldVersion から件数を復元
TS -> SE : oldExecutionContext を復元
@enduml
```

あわせて、マルチスレッド Step の統合テストが追加されました。期待されるステータスは、正常時が `COMPLETED`、コミット失敗時が `FAILED`、ロールバック失敗時が `UNKNOWN` です。

ドキュメントの `scalability.adoc` には、マルチスレッド Step の注意点が追記されました。各スレッドは別々のトランザクションで動く一方、`ChunkContext`（チャンク処理中の情報を持つオブジェクト）はスレッド間で共有されます。そのため、1つのトランザクションがロールバックされると共有状態が不整合になる可能性があり、**マルチスレッド Step では `ExecutionContext` の操作を避けること**が推奨されています。

### issue 本文と diff の齟齬

| 観点 | issue 本文 | diff |
|---|---|---|
| 対象の場面 | アイテム処理中の例外によるロールバック | 復元処理のログとテストは、コミットやロールバック自体の失敗と、マルチスレッド Step が中心 |
| `ExecutionContext` の検証 | ロールバックされることを期待 | 失敗系の2テストは「この場合は未定義」として検証していない。issue の期待動作を直接確かめるテストはない |
| 件数 | read-count と write-count の両方に言及 | `copy()` の対象に read-count は含まれない |
| 時期 | マイルストーンは 6.1.0（`for: backport-to-6.0.x` ラベルあり） | PR の日付は 2021-03-23。6.1.0 での修正との対応関係は確認できない |

### まとめ

この diff は、`ExecutionContext` と件数の復元を改善する変更です。ただし、**この diff だけでは、issue で報告された場面（アイテム処理中の例外）が解消したとは確認できません**。6.1.0 向けに別の修正がある可能性も残ります。

アップグレードを検討する際は、次の点を確認するとよいでしょう。

- `ExecutionContext` に処理済みアイテムの情報を格納しているバッチがあれば、処理中に例外を発生させ、ロールバック後の値を確認する
- マルチスレッド Step で `ExecutionContext` を更新している箇所があれば、使わない設計に見直す

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 3.0.5（issue に記載された影響バージョン。それより前のバージョンで発生するかどうかは、入力情報からは確認できません）
- **バグが発生したコミット**: 入力情報に記載がなく、特定できません（そのためリンクも記載できません）

issue には再現用のテスト [batch-execution-context-test.zip](https://jira.spring.io/secure/attachment/23231/batch-execution-context-test.zip) が添付されています。
