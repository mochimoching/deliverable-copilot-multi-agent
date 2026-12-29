*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 16:47:36に生成されました。*

# @OnSkipInRead/@OnSkipInProcess/@OnSkipInWriteメソッドがChunkOrientedStepBuilder#listener(Object)で無視される

## 課題概要

[#5531](https://github.com/spring-projects/spring-batch/issues/5531) は、`ChunkOrientedStepBuilder#listener(Object)` にスキップ系アノテーション（`@OnSkipInRead` / `@OnSkipInProcess` / `@OnSkipInWrite`）だけを持つリスナーを渡しても、コールバックが一切呼び出されないというバグです。ジョブは正しいスキップ数で完了するため、コールバックが動いていないことに気づきにくい点が厄介です。

### 前提知識

- **スキップと `SkipListener`**: スキップは、指定した例外が発生したアイテムを読み飛ばして処理を続ける機能です。`SkipListener` は、読み込み・処理・書き込みでスキップが起きたときに通知を受け取るインターフェースです。
- **アノテーション方式のリスナー**: インターフェースを実装する代わりに、メソッドへ `@OnSkipInRead` などを付ける書き方です。Spring Batch がこのメソッドを検出し、リスナーとして呼び出せるようにプロキシ（元のオブジェクトを包む代理オブジェクト）でラップして登録します。
- **`ChunkOrientedStepBuilder`**: チャンク指向ステップ（`ChunkOrientedStep`）を組み立てるビルダーです。`new StepBuilder(...).chunk(件数)` のように、チャンクサイズだけを渡して組み立てると、このビルダーが使われます。

### 発生する現象

issue の再現コードでは、読み込み時に1件だけ例外を発生させてスキップしています。結果は次のとおりです。

| 確認項目 | 期待値 | 実際の値 |
|---|---|---|
| `StepExecution` のスキップ数 | 1 | 1 |
| `@OnSkipInRead` メソッドの呼び出し回数 | 1 | **0** |

`@OnSkipInProcess`（処理時のスキップ）と `@OnSkipInWrite`（書き込み時のスキップ）でも、同じようにコールバックが呼ばれません。

### 業務への影響

たとえば、スキップしたデータのログ出力や担当者への通知をこれらのメソッドに任せている場合、データはスキップされているのに記録も通知も残らない、という事態が考えられます（説明用の例であり、issue に記載された事例ではありません）。

5.x では `FaultTolerantStepBuilder`（5.x で `faultTolerant()` を呼び出したときに使われる、スキップやリトライに対応したビルダー）の `listener(Object)` がこれらのアノテーションを処理していました。そのため、5.x から移行して `ChunkOrientedStepBuilder` を使うようにした場合は、同じリスナーが動かなくなる可能性があります。

### 処理の流れ

```plantuml
@startuml
participant "利用者のコード" as User
participant "ChunkOrientedStepBuilder" as Builder
participant "StepListenerFactoryBean" as Factory
participant "ChunkOrientedStep" as Step
participant "リスナー\n(@OnSkipInXxxのみ)" as Listener

User -> Builder : listener(Object)
Builder -> Builder : 対象アノテーションの\n付いたメソッドを収集

alt 修正前：スキップ系が検出対象外
  note over Builder : 収集結果が空のため\nプロキシ化も登録もしない
  User -> Step : execute(stepExecution)
  Step -> Step : 例外発生 → スキップ\n（スキップ数は加算）
  note over Listener : 呼び出されない
else 修正後：スキップ系も検出対象
  Builder -> Factory : プロキシを生成
  Factory --> Builder : リスナープロキシ
  Builder -> Builder : リスナーとして登録
  User -> Step : execute(stepExecution)
  Step -> Step : 例外発生 → スキップ\n（スキップ数は加算）
  Step -> Listener : プロキシ経由で\nコールバック呼び出し
end
@enduml
```

## 原因

`ChunkOrientedStepBuilder#listener(Object)` の検出リストに、スキップ系の3アノテーションが含まれていなかったためです。

このメソッドは、渡されたオブジェクトから対象アノテーションの付いたメソッドを集め、1件以上見つかった場合だけ `StepListenerFactoryBean` を使ってプロキシを作ります。スキップ系アノテーションしか持たないオブジェクトでは収集結果が空になり、プロキシ化も登録も行われませんでした。

一方、検出より後の処理はすでにスキップ系に対応していました。

- `StepListenerMetaData`（アノテーションとリスナーインターフェースの対応を定義する内部クラス）は、3つのアノテーションすべてを `SkipListener` にマッピングしている
- `registerTypedListener`（リスナーを型に応じてステップに登録する内部メソッド）は、`SkipListener` を登録する（[#5347](https://github.com/spring-projects/spring-batch/issues/5347)）

つまり、欠けていたのは入口の検出リストだけです。issue では、[#5451](https://github.com/spring-projects/spring-batch/issues/5451)（`@BeforeStep` / `@AfterStep`）と同じ漏れだと説明されています。

なお、`@BeforeWrite` など検出対象のアノテーションも併せ持つリスナーでは、収集結果が空にならないため、修正前でもスキップ系を含めて登録されていた可能性があります。ただし、これはコードの構造からの推測で、issue には明記されていません。

## 対応方針

[PR [#5532](https://github.com/spring-projects/spring-batch/issues/5532)](https://github.com/spring-projects/spring-batch/pull/5532) では、`ChunkOrientedStepBuilder` の `listener(Object)` に、`@OnSkipInRead`、`@OnSkipInProcess`、`@OnSkipInWrite` の付いたメソッドを収集する処理を追加しています。

```java
listenerMethods.addAll(ReflectionUtils.findMethod(listener.getClass(), OnSkipInRead.class));
listenerMethods.addAll(ReflectionUtils.findMethod(listener.getClass(), OnSkipInProcess.class));
listenerMethods.addAll(ReflectionUtils.findMethod(listener.getClass(), OnSkipInWrite.class));
```

本体コードの変更は、この3行と対応する import 文だけです。これにより、スキップ系アノテーションだけを持つリスナーもプロキシ化されて登録され、`SkipListener` を実装した場合と同様に呼び出されます。

### 追加されたテスト

読み込み・処理・書き込みで1件ずつ例外を発生させ、次の点を確認するテストが追加されています。

- ステップの終了ステータスが `COMPLETED` になる
- スキップ数の合計が3になる
- 3種類のコールバックがそれぞれ1回ずつ呼ばれる

### 利用者側での対応

- `ChunkOrientedStepBuilder` の `listener(Object)` に、`@OnSkipInRead` / `@OnSkipInProcess` / `@OnSkipInWrite` だけを持つリスナーを渡している場合に影響を受けます。
- 影響の有無は、テストで意図的にスキップを発生させ、リスナーのログ出力や呼び出し回数を見て確認します。
- 修正を含むバージョン（マイルストーンは 6.1.0-M2）に上げれば、リスナーのコードを変えなくてもコールバックが呼ばれるようになります。これまで出ていなかったログや通知が出始める点に注意してください。
- 修正を含まないバージョンでは、アノテーションの代わりに `SkipListener` インターフェースを実装する方法が代替になると考えられます。これは issue の「期待される動作」の記述に基づく推測で、公式に案内された回避策ではありません。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 6.0.5、および issue 作成時点（2026-09-09）の main ブランチ。6.0.4 以前の 6.0.x で発生するかどうかは、issue に記載がありません。
- **バグが発生したコミット**: issue と diff には記載がなく、特定できないため、リンクは掲載していません。
- **修正対象のマイルストーン**: 6.1.0-M2。`for: backport-to-6.0.x` ラベルが付いているため 6.0.x 系へのバックポートも対象とみられますが、修正が入る 6.0.x のバージョンは入力情報からは確認できません。
