*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 00:54:58に生成されました。*

# rollback-onlyのトランザクション上でリトライされた書き込みが正常に戻った場合、リトライ後のスキップによる回復が行われない

## 課題概要

`retry`と`skip`を両方設定したフォールトトレラントな`ChunkOrientedStep`で、**リトライした書き込みが「成功したように見える」と、かえってステップが失敗する**という不具合です（[#5686](https://github.com/spring-projects/spring-batch/issues/5686)、マイルストーン 6.1.1）。

本来は、リトライを使い果たすとスキップポリシーによる回復処理に進みます。ところが、rollback-onlyになったトランザクション上でリトライが正常に戻ると、この回復処理に進まず、`FatalStepExecutionException: Unable to process chunk`（ステップを失敗させる例外）でステップが`FAILED`になります。

### 前提となる用語

| 用語 | 補足 |
|---|---|
| rollback-only | トランザクションに付く「もうコミットできない」という印。以降の処理が正常に終わっても、最後は必ずロールバックされる |
| 同じトランザクション内でのリトライ | 書き込みのリトライを、新しいトランザクションではなく、失敗したときと同じトランザクション内で行うこと。`ChunkOrientedStep`の設計どおりの動作 |
| チャンクスキャン | リトライを使い果たした後の回復処理。チャンクのトランザクションをロールバックし、アイテムを1件ずつ、それぞれ新しいトランザクションで再試行する |
| `RetryException` | リトライを使い果たしたことを表す例外。`ChunkOrientedStep`はこれを受けてスキップポリシーを確認する |
| `SilentlyRolledBackException` | 書き込みは正常に戻ったが、トランザクションがrollback-onlyだったことを表す内部的な例外 |
| `OptimisticLockException` | JPAの楽観ロック例外。読み込んでから更新するまでの間に、他の処理が同じ行のバージョンを上げていた場合などに発生する |
| フラッシュ | JPAが保持している変更をSQLとしてDBに送る処理 |
| `hibernate.jdbc.batch_size` | HibernateがSQLをまとめて送る（JDBCバッチ処理）際の件数を指定する設定 |

### 発生条件

次の条件がそろうと発生します。

- `retry`と`skip`を併用している
- 最初の書き込みが失敗し、トランザクションがrollback-onlyとしてマークされる
- 同じトランザクション内でのリトライが、例外をスローせず正常に戻る

典型例は、HibernateのJDBCバッチ処理を有効にしたJPAのフラッシュ失敗です（関連: [#5509](https://github.com/spring-projects/spring-batch/issues/5509)、[#5683](https://github.com/spring-projects/spring-batch/issues/5683)）。ただし、JPAを使わなくても起こります。たとえば、ライターから呼ぶ処理が`PROPAGATION_REQUIRED`（既存のトランザクションがあれば参加する設定）の`TransactionTemplate`などで動き、その中で例外が発生すると、チャンク全体のトランザクションがrollback-onlyになります。

```java
.faultTolerant()
.retry(OptimisticLockException.class)
.retryLimit(3)
.skip(OptimisticLockException.class)
.skipLimit(10)
```

同じ設定・同じ楽観ロック失敗でも、修正前はJDBCバッチ処理の有無で結果が変わっていました。

| JDBCバッチ処理 | 試行2以降のフラッシュ | リトライの扱い | ステップの結果 |
|---|---|---|---|
| 無効 | 例外をスローし続ける | 使い果たされる | スキャンで回復し、完了 |
| 有効 | 例外をスローしない | 成功と見なされる | `FAILED` |

つまり、`retry`と`skip`の設定が同じでも、Hibernateのフラッシュが2回目以降に例外をスローするかどうかで結果が変わっていました。

### 修正前の処理の流れ

```plantuml
@startuml
participant "ChunkOrientedStep" as Step
participant "RetryTemplate" as Retry
participant "ItemWriter" as Writer
participant "トランザクション" as Tx

Step -> Tx : 開始
Step -> Retry : 書き込みを実行
Retry -> Writer : 試行1: write(chunk)
Writer -> Tx : フラッシュ失敗\nrollback-onlyとしてマークされる
Writer --> Retry : OptimisticLockException
Retry -> Writer : 試行2: write(chunk)\n（同じトランザクション）
Writer --> Retry : 正常終了
Retry --> Step : 成功として戻る
Step -> Tx : rollback-onlyか確認
Tx --> Step : true
Step -> Step : SilentlyRolledBackExceptionをスロー
note right of Step
  RetryExceptionではないため
  スキップポリシーを参照せず
  チャンクスキャンにも入らない
end note
Step -> Tx : ロールバック
Step -> Step : FatalStepExecutionExceptionで失敗
@enduml
```

## 原因

リトライが正常に戻っても、書き込みをコミットできるとは限りません。`ChunkOrientedStep`は、この場合をリトライの失敗として扱っていませんでした。

1. **リトライが使い果たされたと見なされない**: 試行2が正常に戻るため、リトライ処理としては成功になります。
2. **スキャンに進めない種類の例外をスローしていた**: `writeChunk`はrollback-onlyを検出しますが、その際にスローするのは内部的な`SilentlyRolledBackException`でした。これは`RetryException`ではないため、スキップポリシーの参照やチャンクスキャンに進みません。
3. **元の例外が失われていた**: 修正前の`doWrite`は戻り値を持たず、途中の試行で起きた例外を`writeChunk`に伝えていませんでした。そのため、`OptimisticLockException`などの本来の原因が、ステップの失敗情報に含まれませんでした。

## 対応方針

失敗した試行の後、rollback-onlyのトランザクション上でリトライが正常に戻った場合は、**リトライを使い果たしたものとして扱う**ように変更されました（修正コミット: [19386c337d19](https://github.com/spring-projects/spring-batch/commit/19386c337d1997bf8b5cbc24c9c1564710323c76)）。

### 変更内容

本体の変更は`ChunkOrientedStep`（`ChunkOrientedStep.java`）の2つのメソッドです。

- **`doWrite`**: 書き込みの試行が失敗するたびに、その例外を記録するようになりました。リトライ後に成功した場合は最後に失敗した試行の例外を、初回で成功した場合は`null`を返します。フォールトトレラントでない場合も`null`を返します。
- **`writeChunk`**: トランザクションがrollback-onlyのとき、`doWrite`の戻り値でスローする例外を分けます。
  - 失敗した試行がある場合: その例外を原因（cause）とする`RetryException`
  - 失敗した試行がない場合: 従来どおり`SilentlyRolledBackException`

```plantuml
@startuml
start
:doWriteで書き込み（必要に応じてリトライ）\n正常に戻る;
if (トランザクションはrollback-only?) then (いいえ)
  :書き込み成功として処理を継続;
  stop
else (はい)
  if (失敗した試行がある?) then (いいえ)
    :SilentlyRolledBackExceptionをスロー;
    :ステップは失敗;
    stop
  else (はい)
    :失敗した試行の例外を原因とする\nRetryExceptionをスロー;
    if (スキップポリシーが例外を受け入れる?) then (はい)
      :ロールバックし、新しい\nトランザクションでチャンクスキャン;
      stop
    else (いいえ)
      :ステップは失敗\n（元の例外が原因になる）;
      stop
    endif
  endif
endif
@enduml
```

### 修正前後の比較

書き込みが正常に戻り、トランザクションがrollback-onlyだった場合の動作です。

| ケース | 修正前 | 修正後 |
|---|---|---|
| リトライ後に正常終了、スキップポリシーが例外を受け入れる | 失敗 | チャンクスキャンで回復 |
| リトライ後に正常終了、スキップポリシーなし | 失敗（元の例外は含まれない） | 失敗（元の例外が原因になる） |
| 一度も失敗していない（参加したトランザクション内の例外をライターが握りつぶした場合など） | 失敗 | 失敗（変更なし） |

3つ目が失敗のままなのは、スキップポリシーに渡すべき「失敗した試行の例外」が存在しないためです。

### 追加されたテスト

JPAで`retry`と`skip`を併用するテストが追加されました。期待値は、ステップが`COMPLETED`、書き込み1、スキップ0、ロールバック1で、対象行の名前が`v2`に更新されることです。スキップが0なのは、チャンクスキャンの新しいトランザクションでアイテムを書き込めたためです。「スキップによる回復」といっても、必ずアイテムが読み飛ばされるわけではありません。

### 業務・アップグレードへの影響

- **見分け方**: 6.0.6または6.1.0で`retry`と`skip`を併用し、`FatalStepExecutionException: Unable to process chunk`（原因は`SilentlyRolledBackException`）でステップが`FAILED`になっていれば、この不具合の可能性があります。
- **取る行動**: 該当する場合は、修正が入る6.1.1への更新を検討してください。6.0.xへのバックポート状況は、入力情報からは確認できていません。
- `retry`と`skip`を併用しているバッチでは、これまで該当条件で`FAILED`になっていたステップが、回復して完了するようになります。スキャンでも書き込みに失敗したアイテムは、スキップされ得ます。ステップが`COMPLETED`でも、`StepExecution`のスキップ件数とロールバック件数を見て、読み飛ばしや競合がなかったか確認してください。
- `retry`のみのバッチは、該当条件では引き続き失敗します。ただし、元の例外を原因として追えるため、調査しやすくなります。
- リトライが同じトランザクション内で行われる点は変わりません（[#5683](https://github.com/spring-projects/spring-batch/issues/5683)を参照）。

### issue本文とdiffの整合性

主要な方針に齟齬は見当たりません。

- diffで追加されたテストは、JPAで`retry`と`skip`を併用するケースのみです。issueにあるJPAを使わない再現方法と、ライターが例外を握りつぶすケースのテストは、このdiffには含まれていません。

## バグの発生タイミング

- **バグの発生したSpring Batchのバージョン**: 6.0.6 および 6.1.0（issueに記載された報告環境。最初に発生したバージョンかどうかは、入力情報からは確認できません）
- **バグが発生したコミット**: 入力情報からは特定できないため、リンクを記載できません。issueには、[#5509](https://github.com/spring-projects/spring-batch/issues/5509)の修正以降、`FatalStepExecutionException`で失敗するようになったとあり、この修正が関連していると推測されます。

なお、`for: backport-to-6.0.x`ラベルが付いていますが、6.0.xへのバックポートの実施状況と対象バージョンは、入力情報からは確認できません。
