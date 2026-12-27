## 課題概要

`Job` や `Step` に個別の `ObservationRegistry` を設定しても、Springコンテキストに `ObservationRegistry` 型のBeanがあると、`BatchObservabilityBeanPostProcessor` がそのBeanで上書きしてしまうバグです（[#5566](https://github.com/spring-projects/spring-batch/issues/5566)）。

業務への影響としては、特定のジョブやステップだけ別の設定で計測するつもりでも、実際にはBean側のレジストリが使われます。

**用語の補足**

- `ObservationRegistry`: Micrometer Observationで、観測（メトリクスやトレースの元になる計測）を登録・管理するオブジェクトです。
- `BeanPostProcessor`: Beanの初期化の前後に処理を差し込むSpringの拡張ポイントです。アプリケーション側で設定した値も、ここで後から書き換えられることがあります。
- `ObservationRegistry.NOOP`: 何も記録しないレジストリです。

**再現条件**

1. `ObservationRegistry` 型のBeanを定義する
2. `Job` に、そのBeanとは別の `ObservationRegistry` を設定する
3. アプリケーションを実行し、`Job` に設定されているレジストリを確認する

```java
@Bean
public Step step1(JobRepository jobRepository) {
    return new StepBuilder("step1", jobRepository)
            .tasklet(new EchoTasklet())
            .observationRegistry(new StepObservationRegistry())  // 個別設定
            .build();
}
```

期待される動作は、個別に設定した `ObservationRegistry` が上書きされずに使われることです。再現例として、[gist](https://gist.github.com/ahrytsiuk/d7951ba37a50b3ebd4cb3ada34bf18f2) と[最小限の完全で検証可能な例](https://github.com/ahrytsiuk/spring-batch-issue)が提示されています。

**処理の流れ（Beanがある場合）**

```plantuml
@startuml
participant "アプリの設定" as App
participant "Job / Step" as Target
participant "BatchObservability\nBeanPostProcessor" as BPP

App -> Target : 独自のObservationRegistryを設定
BPP -> Target : Bean初期化後の後処理
alt 修正前
    BPP -> Target : setObservationRegistry(Bean)
    note right of Target : 独自の設定が失われる
else 修正後
    BPP -> Target : getObservationRegistry()
    Target --> BPP : 独自のレジストリ
    note right of Target : nullでもNOOPでもないので\n上書きしない
end
@enduml
```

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

[PR #5567](https://github.com/spring-projects/spring-batch/pull/5567) の差分では、現在のレジストリが `null` か `ObservationRegistry.NOOP` の場合に限り、Beanを設定するように変更しています。

```java
if (job.getObservationRegistry() == null
        || job.getObservationRegistry() == ObservationRegistry.NOOP) {
    job.setObservationRegistry(observationRegistry);
}
```

- 判定のために、`AbstractJob`、`AbstractStep`、`TaskExecutorJobOperator` に公開メソッド `getObservationRegistry()` を追加しています。
- テストでは、未設定の `Job` / `Step` にBeanが設定されることを追加で確認しています。また、`Job`、`Step`、`TaskExecutorJobOperator` のそれぞれで、設定済みのレジストリが上書きされないことを確認しています。

**issue本文と差分の違い**

- issueが挙げているのは `Job` と `Step` だけですが、差分では `TaskExecutorJobOperator` にも同じ判定を加え、修正範囲を広げています。
- issueでは影響バージョンが「5.0+」とされています。ただし `TaskExecutorJobOperator` は6.0で追加されたクラス（`@since 6.0`）なので、このクラスについては「5.0+」は当てはまりません。

**利用者が注意する点**

- 意図的に `NOOP` を設定しても未設定と区別されず、Beanがあれば置き換えられます。特定の `Job` や `Step` の観測を `NOOP` で無効にすることは、この修正後もできないと読み取れます。
- アップグレード後は個別設定がBeanより優先されます。これまで上書きされていた個別設定がある場合は、観測データの出力先が変わる可能性があるため、確認してください。

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: 5.0以降（報告者の記載「5.0+」による）
- **バグが発生したコミット**: 入力情報からは特定できません。
- **修正対象のマイルストーン**: 6.1.0-RC1
