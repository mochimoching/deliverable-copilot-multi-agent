*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:45:43に生成されました。*

# リファレンスドキュメントのトレーシングの例が、スパンを作成せずジョブを失敗させるハンドラーを登録している

## 課題概要

Spring Batchのリファレンスドキュメントにある[トレーシングのセクション](https://docs.spring.io/spring-batch/reference/spring-batch-observability/micrometer.html#tracing)の設定例に誤りがあり、そのとおりに設定するとジョブが失敗するという課題です。

ドキュメントでは、トレーシングを有効にする唯一の例として`TracingAwareMeterObservationHandler`の登録が示されていました。しかし、これを単独で登録してジョブを実行すると、次の問題が起きます。

- スパンが作成されない
- ジョブのobservation（Micrometerが処理の開始から停止までを記録する単位）を停止するときに`IllegalArgumentException`がスローされ、`JobLauncher.run()`の外まで伝播する

本来は、同じセクションの説明にあるとおり「各ジョブ実行に対して1つのトレース、各ステップ実行に対して1つのスパン」が作成されることが期待されます。

**用語の補足**

- **Observation APIと`ObservationHandler`**: Observation APIは、処理の開始・停止などを「observation」として記録するMicrometerのAPIです。`ObservationRegistry`に登録した`ObservationHandler`が、それをメトリクスやトレースに変換します。
- **トレースとスパン**: スパンは1つの処理区間の記録、トレースは関連するスパンをまとめた一連の処理の記録です。

**登録するハンドラーによる結果の違い**

| 登録するハンドラー | スパン | `spring.batch.*`メーター | ジョブの実行 |
|---|---|---|---|
| `TracingAwareMeterObservationHandler`のみ（修正前の例） | 作成されない | 記載なし | 例外が伝播して失敗 |
| `DefaultTracingObservationHandler`のみ | 3つ | 記載なし | 成功 |
| 両方（修正後の例） | 3つ | 6つ | 成功 |

※ 数値は、taskletステップが2つの[再現用プロジェクト](https://github.com/benelog/spring-batch-practice/tree/main/issue-tracing-handler)での結果です。報告時の環境は、Spring Batch 6.0.4、Micrometer Tracing 1.6.6（OpenTelemetryブリッジ）、OpenTelemetry SDK 1.54.1、Java 21で、Spring Bootは使用していません。「記載なし」は、issueに結果の記載がないことを示します（収集されないという意味ではありません）。

**業務への影響**

- **影響を受ける**: `ObservationRegistry`を手動で設定し、`TracingAwareMeterObservationHandler`を`TracingObservationHandler`の実装なしで登録している場合
- **影響を受けない**:
  - Spring Bootの自動設定でハンドラーを登録している場合（issueによれば、Bootは正しく処理しています）
  - トレーシング用のハンドラーを登録していない場合（トレーシングはデフォルトで無効）

## 原因

`TracingAwareMeterObservationHandler`の役割を取り違え、単独でトレーシングを有効にできるハンドラーとしてドキュメントに記載していたことが原因です。

このハンドラーは、メトリクス用の`MeterObservationHandler`をラップし、トレーシングデータを利用できるようにするデコレーターです（例：メトリクスの値に関連するトレースの情報をひも付けるexemplar）。自身ではスパンを作成しません。

一方、その`onStop()`は、observationのコンテキストに`TracingContext`（トレーシング情報の入れ物）が格納されていることを前提としています。これを格納するのは`TracingObservationHandler`の実装だけなので、単独で登録すると`TracingContext`が見つからず、次の例外になります。

```
java.lang.IllegalArgumentException: Context does not have an entry for key
  [class io.micrometer.tracing.handler.TracingObservationHandler$TracingContext]
	at io.micrometer.tracing.handler.TracingAwareMeterObservationHandler.onStop(TracingAwareMeterObservationHandler.java:78)
	at org.springframework.batch.core.job.AbstractJob.stopObservation(AbstractJob.java:370)
```

修正前後の動作の違いは次のとおりです（ハンドラー間の厳密な呼び出し順ではなく、`TracingContext`の有無に着目した概念図です）。

```plantuml
@startuml
participant "AbstractJob" as Job
participant "observationの\nコンテキスト" as Ctx
participant "DefaultTracing\nObservationHandler" as Tracing
participant "TracingAwareMeter\nObservationHandler" as Meter

== 修正前の例：TracingAwareMeterObservationHandlerのみ ==
Job -> Meter : observationの停止（onStop）
Meter -> Ctx : TracingContextを取得
Ctx --> Meter : エントリなし
Meter --> Job : IllegalArgumentException
note over Job : JobLauncher.run()の外まで伝播

== 修正後の例：両方のハンドラーを登録 ==
Job -> Tracing : observationの開始
Tracing -> Ctx : TracingContextを格納
Job -> Meter : observationの停止（onStop）
Meter -> Ctx : TracingContextを取得
Ctx --> Meter : TracingContext
Meter --> Job : 正常終了
@enduml
```

なお、Spring Bootの自動設定では、スパンを作成する`TracingObservationHandler`のBeanも登録されるため、この問題は起きません。この処理は`TracingAndMeterObservationHandlerGroup.registerMembers()`が担っています。

## 対応方針

issueでは、次の2案が提示されました。

1. スパンを生成する`DefaultTracingObservationHandler`だけを登録する
2. `DefaultTracingObservationHandler`と`TracingAwareMeterObservationHandler`の両方を登録する

PR [#5476](https://github.com/spring-projects/spring-batch/pull/5476)では2の案が採用され、1つのレジストリでメトリクスとトレースの両方を収集する例になりました。変更対象はリファレンスドキュメントの`micrometer.adoc`のみで、Spring Batch本体のコードに変更はありません。

**`micrometer.adoc`の変更内容**

- **説明文の修正**: 登録すべきハンドラーの説明を、`TracingAwareMeterObservationHandler`から、`DefaultTracingObservationHandler`などの`TracingObservationHandler`に変更
- **コード例の修正**: `DefaultTracingObservationHandler`を登録する1行を追加
- **注意書き（NOTE）の追加**: `TracingAwareMeterObservationHandler`はスパンを作成せず、`TracingObservationHandler`も併せて登録する必要があることを明記（issueの修正案にはなく、PRで加えられた変更）

修正後のコード例（抜粋）は次のとおりです。`meterRegistry`と`tracer`は、`ObservationRegistry`のBean定義メソッドの引数として受け取るものです。`tracer`はMicrometer Tracingの`Tracer`で、スパンの作成に使います。

```java
DefaultMeterObservationHandler observationHandler = new DefaultMeterObservationHandler(meterRegistry);
ObservationRegistry observationRegistry = ObservationRegistry.create();
observationRegistry.observationConfig()
        .observationHandler(new DefaultTracingObservationHandler(tracer)) // 追加された行
        .observationHandler(new TracingAwareMeterObservationHandler<>(observationHandler, tracer));
return observationRegistry;
```

**利用者側で必要な対応**

ドキュメントのみの修正なので、Spring Batchをバージョンアップしても手元の設定は直りません。`TracingAwareMeterObservationHandler`だけを登録している場合は、上記のように`DefaultTracingObservationHandler`の登録を自分で追加する必要があります。

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: 6.0.4で報告されています。問題の例は6.0で導入されたもので、報告時点の`main`にも同じ文章がありました。5.xのドキュメントにはハンドラーの例はありませんでした。
- **バグが発生したコミット**: [ef1de538](https://github.com/spring-projects/spring-batch/commit/ef1de538)（"Remove usage of Micrometer's global static meter registry"、[#4968](https://github.com/spring-projects/spring-batch/issues/4968)）

このissueのマイルストーンは6.1.0-M2です。`for: backport-to-6.0.x`ラベルも付いていますが、6.0.xへのバックポートが実施されたかどうかは、入力情報からは確認できません。
