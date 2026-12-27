*（このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.6)によって2026年12月27日に生成されました）*

# BatchObservabilityBeanPostProcessorが手動で設定したobservationRegistryを尊重しない

**Issue番号**: #5566
**状態**: closed | **作成者**: ahrytsiuk | **作成日**: 2026-09-29
**ラベル**: type: bug, in: core, related-to: observability
**マイルストーン**: 6.1.0-RC1
**URL**: https://github.com/spring-projects/spring-batch/issues/5566

## 内容

**バグの説明**
Spring Batchの設定を定義する際、特定の`Job`や`Step`に対してカスタムの`ObservationRegistry`を定義できます。
```java
@Bean
public Job simpleLogJob1(JobRepository jobRepository, Step step1) {
    return new JobBuilder("simpleLogJob1", jobRepository)
            .incrementer(new RunIdIncrementer())
            .observationRegistry(new JobObservationRegistry())   // <---- customization
            .start(step1)
            .build();
}

@Bean
public Step step1(JobRepository jobRepository) {
    return new StepBuilder("step1", jobRepository)
            .tasklet(new EchoTasklet())
            .observationRegistry(new StepObservationRegistry())  // <---- customization
            .build();
}
```

しかし、Spring Contextに`ObservationRegistry`型のBeanが含まれている場合、このカスタマイズは`BatchObservabilityBeanPostProcessor`によって上書きされてしまいます。
- ジョブの上書き: https://github.com/spring-projects/spring-batch/blob/c15bfcea73563f46fa030e1e978c50666b422019/spring-batch-core/src/main/java/org/springframework/batch/core/configuration/annotation/BatchObservabilityBeanPostProcessor.java#L66-L68
- ステップの上書き: https://github.com/spring-projects/spring-batch/blob/c15bfcea73563f46fa030e1e978c50666b422019/spring-batch-core/src/main/java/org/springframework/batch/core/configuration/annotation/BatchObservabilityBeanPostProcessor.java#L69-L71


**環境**
- Spring Batchのバージョン: 5.0+

**再現手順**

1. `ObservationRegistry`型のBeanを設定します
2. バッチの`Job`に対して、（手順1とは異なる）カスタムの`ObservationRegistry`を設定します
3. アプリケーションを実行し、（手順2で定義した）`Job`に何が設定されているかを確認します

**期待される動作**

- `Job`や`Step`に対してカスタム定義した`ObservationRegistry`が使用され、`BatchObservabilityBeanPostProcessor`によって上書きされないこと。

**最小限の完全な再現可能な例**
- [gist](https://gist.github.com/ahrytsiuk/d7951ba37a50b3ebd4cb3ada34bf18f2)
- この課題を再現する[最小限の完全で検証可能な例](https://github.com/ahrytsiuk/spring-batch-issue)。




## コメント

### コメント 1 by fmbenhassine (2026-10-05)

これは妥当な課題です。報告していただき、また例を提供していただきありがとうございます。
