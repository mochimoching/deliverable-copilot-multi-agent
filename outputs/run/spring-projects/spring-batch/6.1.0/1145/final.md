*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 22:48:00に生成されました。*

# トランザクションのロールバック時にStepのExecutionContextが更新される

## 課題概要

チャンク形式の Step で、アイテムの処理中に `ExecutionContext` を更新し、その後に例外が発生すると、業務データはロールバックされるのに `ExecutionContext` は更新されたまま残る、というバグです（[#1145](https://github.com/spring-projects/spring-batch/issues/1145)、元の起票は [BATCH-2457](https://jira.spring.io/browse/BATCH-2457?redirect=false)）。

マイルストーンは 6.1.0 ですが、参照されている PR [#591](https://github.com/spring-projects/spring-batch/issues/591) の diff だけでは、アイテム処理中の例外の場面が直ったとは確認できません。アップグレード時は、自分のバッチで動作を確認する必要があります。

**用語の補足**

- **Step の `ExecutionContext`**: Step の実行状態をキーと値で保持する領域です。`JobRepository` を通じて永続化され、再起動時に「どこまで処理したか」を引き継ぐ用途などに使います。
- **`StepExecution`**: Step の1回の実行を表すオブジェクトです。ステータスや read-count / write-count などの件数を持ち、`ExecutionContext` もここから参照します。

read-count / write-count にも同様の問題が報告されています。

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

影響を受けるのは、処理済みアイテムに関する情報を `ExecutionContext` に格納しているバッチです。DB にコミットされていないアイテムが、コンテキスト上では「処理済み」に見えてしまいます。issue には書かれていませんが、起こり得る例としては、この値を再起動時の開始位置の判断に使っている場合に、未コミットのアイテムを読み飛ばすことが考えられます。同じく起こり得る例として、read-count / write-count を実行結果の監視や件数の突き合わせに使っている場合は、ロールバックされた分が含まれ、DB の実件数と合わない可能性があります。

## 原因

issue から分かるのは、トランザクションのロールバックが `ExecutionContext` や件数に反映されない、という現象までです。根本原因は issue に明記されていません。`ExecutionContext` はメモリ上のオブジェクトであり、DB のロールバックだけでは値が戻らないため、フレームワーク側で明示的に復元しない限り不整合が残る、と解釈できます。

diff からは、修正前の `TaskletStep`（内部クラス `ChunkTransactionCallback`）にも、次のような復元の仕組みがあったことが読み取れます。

- `doInTransaction()`（チャンク1回分のトランザクション内で実行される処理）の開始時に、`StepExecution` の内容を `oldVersion` に退避する
- コミット失敗時に `StepExecution` が更新済みであれば、`afterCompletion()`（コミットやロールバックの完了後に Spring から呼ばれるコールバック）で `copy()` を使って `oldVersion` の内容に戻す
- `copy()` は件数に加えて、version（楽観ロックに使われるバージョン番号）と `ExecutionContext` もまとめてコピーする

この仕組みのどこが issue の現象につながったのかは、issue にも diff にも説明がありません。

## 対応方針

### issue の要望

ロールバック時に、`ExecutionContext` も元の状態に戻ることが期待されています。read-count / write-count についても同様の問題が指摘されています。

### diff（PR [#591](https://github.com/spring-projects/spring-batch/issues/591)）の変更内容

参照されている [PR [#591](https://github.com/spring-projects/spring-batch/issues/591)](https://github.com/spring-projects/spring-batch/pull/591) では、`TaskletStep` の状態の退避・復元方法を見直しています。

`ExecutionContext` は、件数とは別に退避・復元するようになりました。件数は、`JobRepository` の最新状態を取り込んでから加算するようになりました。

| 観点 | 修正前 | 修正後 |
|---|---|---|
| `ExecutionContext` の退避・復元 | `oldVersion` の一部として退避し、`copy()` の中で復元 | 処理開始時に `oldExecutionContext` へ個別に退避し、`afterCompletion()` で `setExecutionContext(oldExecutionContext)` を呼んで復元 |
| 件数の扱い | 最新状態の取り込みはなし | contribution の適用前に `JobRepository` から最新の `StepExecution` を取得し、version が異なれば件数を反映 |
| 状態不明時の扱い | `UNKNOWN` に更新し、`setTerminateOnly()` を呼ぶ | `UNKNOWN` への更新のみ（`setTerminateOnly()` を削除。理由の説明はなし） |

`setTerminateOnly()` は、Step に停止を要求するフラグを立てるメソッドです。`UNKNOWN` で終わった実行はそのままでは再起動できず、状態の確認と手当てが必要になります。

contribution（`StepContribution`）とは、チャンクごとの件数などを一時的に集計し、後から `StepExecution` に加算するためのオブジェクトです。最新の状態に加算し、失敗時には直前の状態へ戻すことで、複数スレッドで動く場合でも件数のずれを防ぐ狙いと考えられます。

```plantuml
@startuml
title 修正後：StepExecution 更新済みでコミットに失敗した場合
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

ドキュメントの `scalability.adoc` には、マルチスレッド Step の注意点が追記されました。各スレッドは別々のトランザクションで動きます。一方、`ChunkContext`（チャンク処理中の情報を持つオブジェクト。ここから Step の `ExecutionContext` にもアクセスできる）はスレッド間で共有されます。そのため、1つのトランザクションがロールバックされると共有状態が不整合になる可能性があり、**マルチスレッド Step では `ExecutionContext` の操作を避けること**が推奨されています。

### issue と diff で食い違う点

| 観点 | issue 本文 | diff |
|---|---|---|
| 対象の場面 | アイテム処理中の例外によるロールバック | 復元処理のログとテストは、コミットやロールバック自体の失敗と、マルチスレッド Step が中心 |
| `ExecutionContext` の検証 | ロールバックされることを期待 | 失敗系の2テストは「この場合は未定義」として検証していない。issue の期待動作を直接確かめるテストはない |
| 件数 | read-count と write-count の両方に言及 | `copy()` の対象に read-count は含まれない |

### まとめ

この diff は `ExecutionContext` と件数の復元を改善する変更ですが、**issue で報告された場面（アイテム処理中の例外）の解消までは確認できません**。PR の日付は 2021-03-23 で、マイルストーンの 6.1.0（`for: backport-to-6.0.x` ラベルあり）での修正との対応関係は確認できず、6.1.0 向けに別の修正がある可能性も残ります。

アップグレードを検討する際は、次の点を確認するとよいでしょう。

- `ExecutionContext` に処理済みアイテムの情報を格納しているバッチがあれば、処理中に例外を発生させ、ロールバック後の値を確認する。値が残る場合は、`ExecutionContext` の値だけで処理済みと判断せず、DB 側の状態と照合する
- マルチスレッド Step で `ExecutionContext` を更新している箇所があれば、使わない設計に見直す。代替案として、`scalability.adoc` で触れられている、入力テーブルに処理済みフラグを持たせる方法（process indicator）がある

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 3.0.5（issue に記載された影響バージョン。それより前のバージョンで発生するかどうかは、入力情報からは確認できません）
- **バグが発生したコミット**: 入力情報に記載がなく、特定できません（そのためリンクも記載できません）

issue には再現用のテスト [batch-execution-context-test.zip](https://jira.spring.io/secure/attachment/23231/batch-execution-context-test.zip) が添付されています。
