*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:29:24に生成されました。*

# spring.batch.job.launch.count が警告なく欠落する: ほとんどの設定経路で JobOperator が ObservationRegistry.NOOP を保持したままになる

## 課題概要

Spring Batch が提供するメトリクスのうち、ジョブの起動回数を表す `spring.batch.job.launch.count` だけが、警告なく欠落するバグです。`spring.batch.job` や `spring.batch.step` など他の `spring.batch.*` メトリクスは記録されるため、欠落に気付きにくくなっています。このメトリクスをダッシュボードやアラートに使っていると、ジョブを起動していても起動回数を監視できません。

- **Issue**: [#5463](https://github.com/spring-projects/spring-batch/issues/5463)（closed）
- **ラベル**: type: bug, in: core, for: backport-to-6.0.x
- **マイルストーン**: 6.1.0-M2

直接の理由は、ジョブの起動を担う `JobOperator` が、`ObservationRegistry` Bean を定義していても `ObservationRegistry.NOOP` を保持したままになることです。

**用語の補足**

- **`ObservationRegistry`**: Micrometer の計測の窓口となるオブジェクトです。登録されたハンドラーを通じて、処理の計測結果がメトリクスなどに変換されます。`ObservationRegistry.NOOP` は「何もしない」実装で、エラーも出さずに計測を無視します。
- **`BeanPostProcessor`**: Bean の初期化前後に処理を差し込む Spring の拡張ポイントです。
- **JDK 動的プロキシ**: インターフェースを実装した代理オブジェクトです。実装クラスを継承していないため、実装クラスに対する `instanceof` は false になります。

### 設定経路ごとの挙動

| 設定経路 | `spring.batch.job.launch.count` | issue 時点の回避策 |
|---|---|---|
| Spring Boot のバッチ自動設定（`@EnableBatchProcessing` なし） | 常に欠落する | 見つかっていない |
| `@EnableBatchProcessing` | Bean 定義の登録順序に依存する | 設定クラス内で `ObservationRegistry` Bean を宣言する |

順序依存は Spring Boot を使わない構成でも発生します。報告者のマルチモジュール構成では、同じビルド内でも CLI モジュールでは欠落し、Web モジュールでは記録されました。1つのモジュールを確認しただけでは、問題を見落とすことがあります。

### 確認時の注意

- 登録順序を自分で調査する場合、`@EnableBatchProcessing` クラスに診断用の `static BeanFactoryPostProcessor` の `@Bean` を追加すると、登録順序が変わり、結果が逆転することがあります。

再現プロジェクトは、[Spring Boot 版](https://github.com/benelog/spring-batch-practice/tree/main/issue-batch-observability)と[非 Boot 版](https://github.com/benelog/spring-batch-practice/tree/main/issue-batch-observability-plain)が公開されています。

## 原因

`JobOperator` にレジストリを渡す経路は複数ありますが、次の3点により、どの経路でも設定が漏れる可能性がありました。

1. **既定値が `NOOP` に固定されている**
   `DefaultBatchConfiguration#getObservationRegistry()` は `ObservationRegistry.NOOP` を固定で返し、それを `JobOperatorFactoryBean` に渡します。Spring Boot の `SpringBootBatchDefaultConfiguration` もこれをオーバーライドしていません。
2. **補完役のポストプロセッサーがプロキシを認識できない**
   `BatchObservabilityBeanPostProcessor` は、後からレジストリを設定するフォールバックです。しかし `bean instanceof TaskExecutorJobOperator` で判定しており、`jobOperator` Bean は `JobOperatorFactoryBean` が作成した JDK 動的プロキシなので、判定は常に false でした。スキップ時に出るのは DEBUG ログだけです。
3. **`@EnableBatchProcessing` での参照の追加が登録順序に依存する**
   `BatchRegistrar` は、`@EnableBatchProcessing` を処理し、`jobOperator` などの Bean 定義を登録する内部クラスです。その実行時点で、`observationRegistryRef`（使用する `ObservationRegistry` の Bean 名を指定する `@EnableBatchProcessing` の属性。デフォルト: `observationRegistry`）の名前の Bean 定義が存在する場合だけ、参照を追加します。Spring Boot が自動設定する `ObservationRegistry` は通常それより後に登録されるため、参照は追加されません。

次の図は、2点目の判定が修正前後でどう変わるかを示したものです。

```plantuml
@startuml
participant "JobOperatorFactoryBean" as FB
participant "Spring コンテナ" as C
participant "BatchObservability\nBeanPostProcessor" as PP
participant "TaskExecutorJobOperator\n(プロキシの実体)" as T

FB -> C : jobOperator Bean\n(JDK 動的プロキシ)
C -> PP : postProcessAfterInitialization(プロキシ)

alt 修正前
  PP -> PP : プロキシ自体を instanceof で判定
  note right of PP : false になりスキップ
  PP --> C : NOOP のまま
else 修正後
  PP -> PP : AopProxyUtils.getSingletonTarget(bean)\nで実体を取り出す
  PP -> PP : 実体を instanceof で判定
  note right of PP : true になる
  PP -> T : setObservationRegistry(registry)
  PP --> C : レジストリ設定済み
end
@enduml
```

## 対応方針

[PR [#5464](https://github.com/spring-projects/spring-batch/issues/5464)](https://github.com/spring-projects/spring-batch/pull/5464) の diff では、原因の2点目にあたるポストプロセッサーを修正しています。

### 変更内容

`BatchObservabilityBeanPostProcessor` を、プロキシ化された Bean も扱えるように変更しました。

- `AopProxyUtils.getSingletonTarget(bean)` で、プロキシの内側にある実体を取り出します。
- 実体を取り出せない（`null` が返る）場合は、従来どおり元の Bean を使います。
- 型の判定と `setObservationRegistry(...)` の呼び出しを、取り出した実体に対して行います。

判定処理は共通のため、`TaskExecutorJobOperator` だけでなく `AbstractJob` と `AbstractStep` にも同じ変更が適用されます。

issue の説明によると、このポストプロセッサーはレジストリを Bean 名ではなく型で取得するため、登録順序と Bean 名の条件にも依存しなくなります。diff でも `getBean(ObservationRegistry.class)` で取得しています。

あわせて、プロキシなしの場合と JDK 動的プロキシの場合の両方でレジストリが設定されることを確認する単体テストが追加されました。Boot の自動設定や `@EnableBatchProcessing` を通した結合テストは、diff に含まれていません。

なお、`getObservationRegistry()` の `NOOP` 固定は変わらず、後段のポストプロセッサーが実際のレジストリで上書きする方式です。issue で提案された、メトリクスの二重記録に関するドキュメントの注記は、今回の変更に含まれません。

### 業務への影響と対処

- **Spring Boot の自動設定を使う場合（`@EnableBatchProcessing` なし）**: 修正を含まないバージョンでは、`ObservationRegistry` Bean を宣言しても `spring.batch.job.launch.count` は記録されません。issue 時点でアプリ側の回避策は見つかっていないため、修正を含むバージョン（6.1.0-M2 以降）への更新が対処になります。
- **修正を含まないバージョンで `@EnableBatchProcessing` を使う場合**: `@EnableBatchProcessing` を付けた設定クラスの中で、`observationRegistryRef` と一致する名前（デフォルト: `observationRegistry`）の `ObservationRegistry` Bean を宣言すると、登録順序に依存せず紐付けられます。Spring Boot を使わない場合は、`DefaultMeterObservationHandler` を `ObservationRegistry` に登録する必要があります。

  ```java
  @Configuration
  @EnableBatchProcessing
  public class BatchConfig {

    @Bean
    public ObservationRegistry observationRegistry(MeterRegistry meterRegistry) {
      // Spring Boot の場合はハンドラー登録を省き、return ObservationRegistry.create(); だけにする
      ObservationRegistry observationRegistry = ObservationRegistry.create();
      observationRegistry.observationConfig()
          .observationHandler(new DefaultMeterObservationHandler(meterRegistry));
      return observationRegistry;
    }
  }
  ```

- **Spring Boot で `ObservationRegistry` Bean を自分で宣言する場合**: `DefaultMeterObservationHandler` は手動で登録せず、`return ObservationRegistry.create();` だけにします。Boot がハンドラーを自動で付加するため、リファレンスドキュメントのスニペットをそのまま使うと、すべての `spring.batch.*` メトリクスが二重に記録されます。これは今回の欠落とは別の問題で、diff では対応されていません。
- **アップグレード後の確認**: `spring.batch.job.launch.count` が記録されているかを、モジュールごとに確認すると確実です。Spring Boot Actuator を使っている場合は、ジョブを1回実行した後に `/actuator/metrics` で確認します。メーターは最初のジョブ起動時に作成されるため、起動直後は正常時でも表示されません。

関連 issue: [#4222](https://github.com/spring-projects/spring-batch/issues/4222)、[#4226](https://github.com/spring-projects/spring-batch/issues/4226)

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 6.0.4（Spring Boot 4.1.0 との組み合わせで報告）。これは報告時の環境であり、どのバージョンから問題があったかは issue と PR の記載からは特定できません。
- **バグが発生したコミット**: issue と PR に記載がなく、特定できません。

修正のマイルストーンは 6.1.0-M2 です。6.0.x へのバックポートを示すラベル（for: backport-to-6.0.x）も付いていますが、実施の有無と修正が入る 6.0.x のバージョンは、issue と PR の記載からは確認できません。
