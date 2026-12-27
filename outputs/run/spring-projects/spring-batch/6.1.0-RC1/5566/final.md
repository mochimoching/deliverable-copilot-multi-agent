*このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.6)によって2026年12月27日に生成されました。*

## 課題概要

`Job`、`Step`、`TaskExecutorJobOperator`（ジョブの起動や停止などを行う`JobOperator`の実装クラス（6.0で追加））に個別の `ObservationRegistry` を設定しても、Springコンテキストに `ObservationRegistry` 型のBeanがあると、`BatchObservabilityBeanPostProcessor` がそのBeanで上書きしてしまうバグです（[#5566](https://github.com/spring-projects/spring-batch/issues/5566)）。

業務への影響としては、特定のジョブやステップだけ別の設定で計測するつもりでも、実際にはBean側のレジストリが使われます。修正対象は6.1.0-RC1です。

**用語の補足**

- `ObservationRegistry`: Micrometer Observationで、観測（メトリクスやトレースの元になる計測）を登録・管理するオブジェクトです。
- `BeanPostProcessor`: Beanの初期化の前後に処理を差し込むSpringの拡張ポイントです。アプリケーション側で設定した値も、ここで後から書き換えられることがあります。
- `ObservationRegistry.NOOP`: 何も記録しないレジストリです。

**再現条件**

利用中の構成で `BatchObservabilityBeanPostProcessor` が登録されているか確認が必要です。

1. `ObservationRegistry` 型のBeanを定義する
2. `Job` または `Step` に、そのBeanとは別の `ObservationRegistry` を設定する
3. アプリケーションを実行し、`Job` または `Step` に設定されているレジストリを確認する

次は `Step` の例です。`StepObservationRegistry` は報告者のサンプルにある独自の実装を想定した名前で、標準クラスではありません。

```java
@Bean
public Step step1(JobRepository jobRepository) {
    return new StepBuilder("step1", jobRepository)
            .tasklet(new EchoTasklet())
            .observationRegistry(new StepObservationRegistry())  // 個別設定
            .build();
}
```

期待される動作は、個別に設定した `ObservationRegistry` が上書きされずに使われることです。

再現用のサンプルは[gist](https://gist.github.com/ahrytsiuk/d7951ba37a50b3ebd4cb3ada34bf18f2)と[再現用リポジトリ](https://github.com/ahrytsiuk/spring-batch-issue)にあります。

**設定内容ごとの結果（`ObservationRegistry` 型のBeanがある場合）**

| `Job` / `Step` などの設定 | 修正前 | 修正後 |
|---|---|---|
| 未設定 | Beanを使用 | Beanを使用 |
| `NOOP` を設定 | Beanを使用 | Beanを使用 |
| 独自のレジストリを設定 | Beanを使用（上書き） | 独自のレジストリを使用 |

## 原因

`BatchObservabilityBeanPostProcessor` の後処理（`postProcessAfterInitialization`）が、設定済みかどうかを確認せず、常に `setObservationRegistry` を呼んでいたためです。該当箇所は次のとおりです。

- [ジョブの上書き](https://github.com/spring-projects/spring-batch/blob/c15bfcea73563f46fa030e1e978c50666b422019/spring-batch-core/src/main/java/org/springframework/batch/core/configuration/annotation/BatchObservabilityBeanPostProcessor.java#L66-L68)
- [ステップの上書き](https://github.com/spring-projects/spring-batch/blob/c15bfcea73563f46fa030e1e978c50666b422019/spring-batch-core/src/main/java/org/springframework/batch/core/configuration/annotation/BatchObservabilityBeanPostProcessor.java#L69-L71)

## 対応方針

[PR [#5567](https://github.com/spring-projects/spring-batch/issues/5567)](https://github.com/spring-projects/spring-batch/pull/5567) の差分では、現在のレジストリが `null` か `ObservationRegistry.NOOP` の場合に限り、Beanを設定するように変更しています。

この修正では、`null` と `NOOP` を「個別設定なし」とみなします。`NOOP` は未設定時の初期値としても使われる（`TaskExecutorJobOperator` のJavadocに明記）ため、利用者が意図して設定した `NOOP` とは区別できません。

```java
if (job.getObservationRegistry() == null
        || job.getObservationRegistry() == ObservationRegistry.NOOP) {
    job.setObservationRegistry(observationRegistry);
}
```

- 判定のために、`AbstractJob`、`AbstractStep`、`TaskExecutorJobOperator` に公開メソッド `getObservationRegistry()` を追加しています。
- テストでは、未設定の `Job` / `Step` にBeanが設定されることを追加で確認しています。また、`Job`、`Step`、`TaskExecutorJobOperator` のそれぞれで、設定済みのレジストリが上書きされないことを確認しています。

**利用者が注意する点**

- `NOOP` を設定しても、`ObservationRegistry` 型のBeanがあれば、そのBeanに置き換えられます。そのため、修正後も `NOOP` の設定で特定の `Job` や `Step` の観測を止めることはできません。
- アップグレード後は個別設定がBeanより優先されます。`.observationRegistry(...)` や `setObservationRegistry(...)` をコード内で検索し、該当があれば、更新後にメトリクスやトレースが想定した出力先に届くか、既存のダッシュボードやアラートに欠けが出ないかを確認してください。

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: 5.0以降（報告者の記載）。`TaskExecutorJobOperator` は6.0で追加されたため、6.0以降が対象
- **バグが発生したコミット**: issueと修正差分からは特定できません
- **修正対象のマイルストーン**: 6.1.0-RC1
