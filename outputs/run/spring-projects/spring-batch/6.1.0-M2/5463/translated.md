*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:27:11に生成されました）*

# spring.batch.job.launch.count が警告なく欠落する: ほとんどの設定経路で JobOperator が ObservationRegistry.NOOP を保持したままになる

**Issue番号**: #5463
**状態**: closed | **作成者**: benelog | **作成日**: 2026-07-19
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5463

## 内容

**バージョン**: Spring Batch 6.0.4 (Spring Boot 4.1.0)

リファレンスドキュメントでは、提供されるメトリクスの1つとして`spring.batch.job.launch.count`が挙げられており、メトリクス収集を有効にするための`ObservationRegistry`のBean定義が示されています。しかし実際には、`JobOperator`はたいてい`ObservationRegistry.NOOP`を保持したままになるため、他のすべての`spring.batch.*`メトリクスが記録される一方で、このメトリクスだけが警告なく欠落します。これが機能するかどうかは、アプリケーション側で明示的に指定できるものではありません。Spring Bootのバッチ自動設定では決して機能せず、`@EnableBatchProcessing`ではBean定義の順序に依存します。

1. `DefaultBatchConfiguration#getObservationRegistry()`は、ハードコードされた`ObservationRegistry.NOOP`を返し、それを`JobOperatorFactoryBean`に渡します。Spring Bootの`SpringBootBatchDefaultConfiguration`はこれをオーバーライドしていないため、`ObservationRegistry` Beanを宣言してもオペレーターには何の効果もありません。
2. フォールバックである`BatchObservabilityBeanPostProcessor`は`bean instanceof TaskExecutorJobOperator`をチェックしますが、`jobOperator` Beanは`JobOperatorFactoryBean`によって作成されたJDK動的プロキシであるため、このチェックは常にfalseとなり、オペレーターは警告なくスキップされます（DEBUGログのみ）。
3. `@EnableBatchProcessing`を使用する場合、`BatchRegistrar`が`observationRegistry`プロパティの参照を追加するのは、レジストラの実行時に、`observationRegistryRef`で指定された名前（デフォルト: `observationRegistry`）のBean定義がすでに存在する場合だけです。Spring Bootが自動設定する`ObservationRegistry`は通常それより後に登録される（遅延インポート）ため、参照は追加されません。これは必ず失敗するというものではなく順序の条件であり、どちらの結果にもなり得ます（後述）。

**最小限の再現プロジェクト**: <https://github.com/benelog/spring-batch-practice/tree/main/issue-batch-observability> (`./gradlew bootRun`)

```
[DIAG] spring.batch meters recorded = [spring.batch.job, spring.batch.job.active, spring.batch.step, spring.batch.step.active]
[DIAG] spring.batch.job.launch.count present = false
[DIAG] jobOperator target class = ...TaskExecutorJobOperator, observationRegistry = ObservationRegistry.NOOP
```

`custom-registry`プロファイルでは、リファレンスドキュメントにある`ObservationRegistry`のスニペットをそのまま使用しています。それでも`launch.count`は欠落したままであり、さらに副作用として、Bootアプリケーションではすべての`spring.batch.*`メトリクスが二重に記録されます（手動で登録した`DefaultMeterObservationHandler`に加えて、Bootがすべての`ObservationRegistry` Beanに付加するハンドラーがあるため）。

同じリポジトリにあるプレーンなSpring（非Boot）の再現プロジェクト（[issue-batch-observability-plain](https://github.com/benelog/spring-batch-practice/tree/main/issue-batch-observability-plain)、`./gradlew run`）は、原因3の順序依存性がSpring Bootなしでも存在することを示しています。別の設定クラスで宣言された同じ`ObservationRegistry` Beanは、そのクラスが`@EnableBatchProcessing`クラスより前に登録された場合にのみ紐付けられます。

**順序の条件はどちらの結果にもなり得る**

原因3は順序の条件であるため、同じアプリケーションのモジュール間でも結果が異なります。私のマルチモジュールのBootアプリケーションでは、共有の`@EnableBatchProcessing`クラスから`ObservationRegistry` Beanを削除すると、プレーンなCLIモジュールではこのメトリクスが消えますが、同じビルド内のWebモジュールでは引き続き記録されます。そのモジュールが取り込む追加の自動設定が、たまたま`BatchRegistrar`の実行前に`observationRegistry`のBean定義を登録するためです。これが、この不具合を見落としやすくしている要因です。1つのモジュールを確認しただけでは、メトリクスに問題がないように見えることがあります。

これを再現する際に知っておくとよい点が2つあります。

- メーターは最初のジョブ起動時に作成されるため、起動直後の`/actuator/metrics`には、いずれの場合も表示されません。この確認は、ジョブが実行された後でのみ意味を持ちます。
- `@EnableBatchProcessing`クラスに診断用の`static BeanFactoryPostProcessor`の`@Bean`を追加すると、登録順序そのものが変わり、測定中に結果が逆転する可能性があります。

**回避策（アプリケーション側）**

リファレンスドキュメントの`ObservationRegistry` Bean定義を`@EnableBatchProcessing`設定クラスの中に配置すると、紐付けが登録順序に依存しなくなります。

```java
@Configuration
@EnableBatchProcessing
public class BatchConfig {

  @Bean
  public ObservationRegistry observationRegistry(MeterRegistry meterRegistry) {
    ObservationRegistry observationRegistry = ObservationRegistry.create();
    observationRegistry.observationConfig()
        .observationHandler(new DefaultMeterObservationHandler(meterRegistry));
    return observationRegistry;
  }
}
```

- このBean定義はドキュメントのスニペットから変更していません。これを確実に機能させているのは、ドキュメントに記載されていない2つの要件です（ドキュメントのスニペットには、それを囲むクラスが示されていません）。1つは、`BatchRegistrar`の実行時にBean定義がすでに存在していなければならないことで、これは`@EnableBatchProcessing`クラスの中で宣言することで保証されます。もう1つは、Bean名が`observationRegistryRef`（デフォルト: `observationRegistry`）と一致していなければならないことです。
- Spring Bootアプリケーションでは、手動の`DefaultMeterObservationHandler`を省略する必要があります（`return ObservationRegistry.create();`だけで十分です）。Bootは、自動設定された`MeterRegistry`に紐付けられた`DefaultMeterObservationHandler` Beanを自動設定し（`MetricsAutoConfiguration`）、`ObservationRegistryPostProcessor`がそれをすべての`ObservationRegistry` Beanに付加します。上記のハンドラーを登録するスニペットを使用すると、同じハンドラークラスが二重に付加され、すべての`spring.batch.*`メトリクスが二重に記録されます。
- Bootの自動設定経路（`@EnableBatchProcessing`なし）に対する回避策は見つけられませんでした。`DefaultBatchConfiguration#getObservationRegistry()`は、ユーザー定義のBeanに関係なくNOOPをハードコードしています。

**考えられる修正**

- `DefaultBatchConfiguration#getObservationRegistry()`で、NOOPをハードコードする代わりに、アプリケーションコンテキストからレジストリを解決します。例: `getBeanProvider(ObservationRegistry.class).getIfUnique(() -> ObservationRegistry.NOOP)`。これにより、Bootの自動設定経路も修正されます。
- `BatchObservabilityBeanPostProcessor`をプロキシに対応させます。例えば、`instanceof`チェックの前に`AopProxyUtils.getSingletonTarget(bean)`でアンラップすることで、プロキシ化された`jobOperator` Beanをすべての経路で処理できるようになります。このポストプロセッサーはBeanファクトリーから型でレジストリを解決するため、順序とBean名の条件も取り除かれます。
- ドキュメント: Spring Bootアプリケーションでは、`DefaultMeterObservationHandler`を手動で登録せずに`ObservationRegistry` Beanを宣言すべきであることを注記します（Bootがハンドラーを自動的に付加するため）。現在のスニペットでは、メトリクスが二重にカウントされます。

関連: [#4222](https://github.com/spring-projects/spring-batch/issues/4222), [#4226](https://github.com/spring-projects/spring-batch/issues/4226)
