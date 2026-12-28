*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 00:44:48に生成されました）*

# LateBindingAutowireCandidateResolverが子ジョブのアプリケーションコンテキストのBeanを解決できない

**Issue番号**: #5677
**状態**: closed | **作成者**: Ksul | **作成日**: 2026-11-20
**ラベル**: type: bug, in: core
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5677

## 内容

**バグの説明**

Spring Batch 6.0.6から6.1.0にアップグレードした後、`AutomaticJobRegistrar`と`GenericApplicationContextFactory`によって作成された子アプリケーションコンテキストで定義されているBeanの依存性注入が失敗します。

親アプリケーションコンテキストには、Spring Batchのインフラストラクチャが含まれています。各ジョブ設定は、非推奨のモジュラージョブ設定インフラストラクチャを使用して、専用の子アプリケーションコンテキストにロードされます。

ステップスコープの`ItemReader`がジョブの子コンテキストで定義され、同じ子コンテキストの別のBeanに注入されています。Spring Batch 6.1.0では、アプリケーションコンテキストの初期化が次のエラーで失敗します。
```
org.springframework.beans.factory.NoSuchBeanDefinitionException:
No bean named 'reader' available
```
この課題は、`@JobParameter`のサポートのために導入された`LateBindingAutowireCandidateResolver`に関連しているようです。
 
委譲先の`AutowireCandidateResolver`が、ジョブの子アプリケーションコンテキストの`BeanFactory`ではなく、アプリケーションのルート`BeanFactory`に関連付けられたままになっているようです。その結果、候補の解決中に実行されるBeanのルックアップが、ルートコンテキストに対して実行されます。

**環境**

- Spring Batch: 6.1.0
 - 動作が確認されている最後のバージョン: Spring Batch 6.0.6
 - Java: 25
 - ビルドツール: Maven
 - Springコンテキストの設定: Javaベースの設定
 - データベース: 不要

**再現手順**

1.  `@EnableBatchProcessing(modular = true)`を使用して親アプリケーションコンテキストを作成します。
2. `AutomaticJobRegistrar`が必要とする`JobRegistry`を提供します。
```   
@Bean
JobRegistry jobRegistry() {
   return new MapJobRegistry();
}
```

3. `GenericApplicationContextFactory`を使用してジョブ設定を登録します。
```   
@Bean
InitializingBean registerJobContext(AutomaticJobRegistrar automaticJobRegistrar) {
   return () -> automaticJobRegistrar.addApplicationContextFactory(
            new GenericApplicationContextFactory( MyJobConfiguration.class));
}
```
 4. ジョブの子コンテキストでステップスコープの`ItemReader`を定義し、同じコンテキストの別のBeanに注入します。
```
@Configuration(proxyBeanMethods = false)
static class MyJobConfiguration {

       @Bean
        public Job footballJob(JobRepository jobRepository, Step myStep) {
            return new JobBuilder("myJob", jobRepository)
                    .start(myStep)
                    .build();
        }

        @Bean
        public Step myStep(JobRepository jobRepository,
                           ItemReader<String> reader,
                           ItemWriter<String> writer) {
            return new StepBuilder(jobRepository)
                    .<String, String>chunk(10)
                    .reader(reader)
                    .writer(writer)
                    .build();
        }

        @Bean
        @StepScope
        ItemWriter<String> writer() {
            return chunk -> {
                // nothing
            };
        }

    @Bean
    @StepScope
    ItemReader<String> reader() {
        return () -> null;
    }
}
```
5. Spring Batch 6.1.0で親アプリケーションコンテキストを起動します

**期待される動作**

ジョブの子アプリケーションコンテキストで定義されたBeanは、その子コンテキストのBeanファクトリに対して解決されるべきです。

**最小限の完全な再現可能な例**

この課題を再現する最小限のMavenプロジェクトを添付しています。

失敗するテストは次のコマンドで実行します。
`mvn clean test -Dspring-batch.version=6.1.0`
成功するテストは次のコマンドで実行します。
`mvn clean test -Dspring-batch.version=6.0.6`

[spring-batch-6.1-reproducer.zip](https://github.com/user-attachments/files/35159981/spring-batch-6.1-reproducer.zip)
