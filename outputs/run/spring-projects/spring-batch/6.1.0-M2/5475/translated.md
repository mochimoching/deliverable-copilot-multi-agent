*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:43:47に生成されました）*

# リファレンスドキュメントのトレーシングの例が、スパンを作成せずジョブを失敗させるハンドラーを登録している

**Issue番号**: #5475
**状態**: closed | **作成者**: benelog | **作成日**: 2026-08-03
**ラベル**: in: documentation, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5475

## 内容

**バグの説明**

リファレンスドキュメントの[トレーシングのセクション](https://docs.spring.io/spring-batch/reference/spring-batch-observability/micrometer.html#tracing)には、「`TracingAwareMeterObservationHandler`のような、トレーシングをサポートする」`ObservationHandler`を登録するように書かれており、唯一の例としてこのハンドラーが示されています。

このハンドラーはスパンを作成しません。Javadocでは「別のハンドラーをラップし、そのハンドラーでトレーシングデータを利用できるようにするハンドラー（例: exemplar）」と説明されています。ドキュメントのとおりにこれを単独で登録すると、スパンは作成されず、ジョブのobservationの停止時に例外がスローされます。

**環境**

Spring Batch 6.0.4（`main`にも同じ文章があります）、Micrometer Tracing 1.6.6（OpenTelemetryブリッジを使用）、OpenTelemetry SDK 1.54.1、Java 21。ドキュメントに記載されている設定は手動のものであるため、Spring Bootは使用していません。データベースも使用しておらず、ジョブは`ResourcelessJobRepository`上で実行されます。

**再現手順**

ドキュメントのとおりにレジストリを設定し、任意のジョブを実行します。

```java
ObservationRegistry observationRegistry = ObservationRegistry.create();
observationRegistry.observationConfig()
        .observationHandler(new TracingAwareMeterObservationHandler<>(
                new DefaultMeterObservationHandler(meterRegistry), tracer));
```

ジョブとそのステップは`.observationRegistry(observationRegistry)`を指定して構築し、スパンはOpenTelemetry SDKの`InMemorySpanExporter`で収集します。スパンは作成されず、ジョブのobservationの停止時にスローされた例外が`JobLauncher.run()`の外まで伝播します。

```
java.lang.IllegalArgumentException: Context does not have an entry for key
  [class io.micrometer.tracing.handler.TracingObservationHandler$TracingContext]
	at io.micrometer.tracing.handler.TracingAwareMeterObservationHandler.onStop(TracingAwareMeterObservationHandler.java:78)
	at org.springframework.batch.core.job.AbstractJob.stopObservation(AbstractJob.java:370)
```

**期待される動作**

同じセクションで約束されている「各ジョブ実行に対して1つのトレース、各ステップ実行に対して1つのスパン」という内容です。

**最小限の完全な再現可能な例**

https://github.com/benelog/spring-batch-practice/tree/main/issue-tracing-handler

taskletステップが2つで、Spring Bootは使用していません。`./gradlew run`は、ドキュメントに記載されたハンドラー、トレーシングハンドラー、その両方のそれぞれで同じジョブを実行します。`./gradlew test`は3つすべてを検証し、ドキュメントに記載されたものだけが失敗します。

**原因**

`TracingAwareMeterObservationHandler.onStop()`は`TracingContext`を必要としますが、これをobservationコンテキストに格納するのは`TracingObservationHandler`の実装だけです。これはデコレーターであり、スパンを生成するハンドラーと併用する場合にのみ使用できます。Bootはこれを正しく処理しています。`TracingAndMeterObservationHandlerGroup.registerMembers()`は`TracingObservationHandler`のBeanを登録し、`MeterObservationHandler`のインスタンスのみをラップします。したがって、影響を受けるのはドキュメントに示されている手動設定です。

**修正案**

スパンを生成するハンドラーを登録するか、

```java
observationRegistry.observationConfig()
        .observationHandler(new DefaultTracingObservationHandler(tracer));
```

または、この例がメトリクスとトレーシングを合わせて扱うことを意図していたのであれば（すぐ上のメトリクスのセクションでは、同じ名前のBeanに`DefaultMeterObservationHandler`を登録しています）、両方を登録します。

```java
observationRegistry.observationConfig()
        .observationHandler(new DefaultTracingObservationHandler(tracer))
        .observationHandler(new TracingAwareMeterObservationHandler<>(
                new DefaultMeterObservationHandler(meterRegistry), tracer));
```

再現用プロジェクトは両方をカバーしています。1つ目では3つのスパン、2つ目では3つのスパンと6つの`spring.batch.*`メーターが得られます。スニペットの上にある文も変更する必要があります。チームが望ましいと考えるどちらの方法でも、喜んでPRを提出します。

この例は6.0で導入されました（コミット ef1de538、"Remove usage of Micrometer's global static meter registry"、[#4968](https://github.com/spring-projects/spring-batch/issues/4968)）。5.xのドキュメントにはハンドラーの例はありませんでした。


## コメント

### コメント 1 by benelog (2026-08-03)

2つ目の案（両方のハンドラーを登録する）のPRを提出しました: [#5476](https://github.com/spring-projects/spring-batch/issues/5476)
