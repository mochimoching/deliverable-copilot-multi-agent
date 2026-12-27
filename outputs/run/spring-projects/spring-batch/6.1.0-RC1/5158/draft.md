## 課題概要

リモートパーティションジョブ（コントローラー／ワーカー構成）で、コントローラーが停止している間にワーカーがパーティションを完了し、その後コントローラージョブを再起動すると、アグリゲーターに**空の `StepExecution` リスト**が渡される、という課題です（[#5158](https://github.com/spring-projects/spring-batch/issues/5158)）。

**用語補足**
- **リモートパーティション**: コントローラー（マネージャー）がデータを分割し、各パーティションの処理をリモートのワーカーに委譲する方式です。
- **アグリゲーター**: `StepExecutionAggregator`。各パーティションの `StepExecution` の結果（件数など）をコントローラー側のステップに集約します。
- **`SimpleStepExecutionSplitter`**: 分割（`split()`）を担い、再起動時は「再実行が必要なパーティション」だけを返すのが仕様です。

Pod が強制終了されるような運用では、再起動後に全パーティションが成功済みでも、コントローラージョブが FAILED のままになり得ます。報告者の環境は Spring Boot 4.0.0、batch 6.0.0、batch-integration 6.0.0、JDK21 ですが、batch 5 でも発生するとのことです。再現用サンプルは [brian-mcnamara/SpringBatch6（shutdownAggregator ブランチ）](https://github.com/brian-mcnamara/SpringBatch6/tree/shutdownAggregator)にあり、[235行目](https://github.com/brian-mcnamara/SpringBatch6/blob/shutdownAggregator/src/main/java/com/example/batchpartitionbug/BatchPartitionBugApplication.java#L235)でアグリゲーターに2件のステップ実行が渡されることを期待しています。

**副次的な問題**（コメント8でメンテナーが指摘）: 全パーティションが完了していたケースに限らず、パーティション化された再起動後はマネージャーステップの集約メトリクスが誤ります。1つが完了、1つが失敗し、各3件を書き込んだ例です。

| 実行 | managerStep のステータス | writeCount |
|---|---|---|
| run 1 | FAILED | 6（正しい） |
| run 2（再起動） | COMPLETED | 3（本来は 6） |

```plantuml
@startuml
participant "コントローラー\n(PartitionStep)" as C
participant "SimpleStepExecutionSplitter" as S
participant "ワーカー" as W
participant "アグリゲーター" as A

C -> S : split()（初回）
C -> W : パーティションを投入
note over C : コントローラー停止（Pod 強制終了）
W -> W : パーティション完了
C -> S : 再起動後 split()
S --> C : 空（完了済みは除外）
C -> A : 空の StepExecution リスト
note right of A : 完了済みの結果が集約されない
@enduml
```

議論の経緯は次のとおりです。

| 時期 | 見解 |
|---|---|
| コメント1（banseok1216） | 「再実行が必要なものだけ返す」現在の再起動の意図どおりで、意図された動作に見える |
| コメント3（fmbenhassine） | 全パーティションが成功しているのにジョブが FAILED になるためバグ。再オープン |
| コメント8（fmbenhassine） | `57558bd35` で修正 |

関連: [#4831](https://github.com/spring-projects/spring-batch/issues/4831)

## 原因

報告時点では、`SimpleStepExecutionSplitter` が完了済みの実行をフィルタリングして除外することが原因とされていました。

最終的なメンテナーの結論（コメント8）は次のとおりです。
- `SimpleStepExecutionSplitter.split()` は仕様どおりに動作しており、問題はありません。`split()` は再起動が必要な実行のみを返すと規定されており、これを変えると、`split()` を直接呼ぶ `PartitionHandler` が完了済みの作業をワーカーに再ディスパッチしてしまいます。
- 実際のバグは 1 段階上の `PartitionStep` にあります。`PartitionHandler` の結果を「今回実行したパーティション」と「集約すべきパーティション」の両方の意味で使っています。この 2 つは本来別の集合ですが、再起動時には後者が前者に潰れていました。
- `RemoteStepExecutionAggregator` も、現在の `JobExecution` に属さないものをすべて破棄していました。

## 対応方針

### issue 本文（コメント8）の内容

コミット `57558bd35` で修正されました。
- `PartitionStep` が、ハンドラーの結果と、同じジョブインスタンスの以前の実行ですでに完了したパーティションとの**和集合**を集約対象にします。
- パーティション名をキーにして二重カウントを防ぎます。
- `RemoteStepExecutionAggregator` に小さな変更を加えます。
- `SimpleStepExecutionSplitter.split()` の契約は変更しません。

この修正で、書き込み件数の誤りも解消されます。再現リポジトリを提供した brian-mcnamara さんと、PR を作成した answndud さんに謝意が示されています。別のアプローチを取った理由は [#5318](https://github.com/spring-projects/spring-batch/issues/5318) で説明されているとあります。

### diff（PR #5318）の内容

`input_diff.txt` は、不採用となった answndud さんの [PR #5318](https://github.com/spring-projects/spring-batch/pull/5318) のものです。
- `SimpleStepExecutionSplitter.split()`: 完了済みのパーティションが別の `JobExecution` のものであれば、結果に含めるようにします。
- `AbstractPartitionHandler.handle()`: COMPLETED の実行を `doHandle` に渡さず、戻り値にだけ合流させます。
- 追加テスト: `PartitionStepTests`、`SimpleStepExecutionSplitterTests`、`TaskExecutorPartitionHandlerTests`。全パーティション完了後の再起動で集約対象が 2 件になること、完了済みが再実行されないことを確認します。

### 齟齬について

| 観点 | 採用された修正（`57558bd35`） | diff（PR #5318） |
|---|---|---|
| 修正箇所 | `PartitionStep`、`RemoteStepExecutionAggregator` | `SimpleStepExecutionSplitter`、`AbstractPartitionHandler` |
| `split()` の契約 | 変更しない（再起動が必要な実行のみ） | 変更する（完了済みも返す） |
| 完了済みの扱い | `PartitionStep` 側で和集合を取って集約 | splitter が返し、ハンドラーが再実行せず戻り値に合流 |

**issue 本文と diff には齟齬があります。** diff は、メンテナーが「変えたくない」とした `split()` の契約をまさに変更しており、実際にマージされた修正とは方針が逆です。`57558bd35` 自体の diff は入力に含まれていないため、実際の変更ファイルやコードの詳細は本文の説明からしか確認できません。

## バグの発生タイミング

- **バージョン**: 6.0.0（Spring Boot 4.0.0、JDK21）で報告されました。本文に「batch 5 でも発生する」とありますが、5.x のどのバージョンからかは入力からは分かりません。修正は 6.1.0-RC1 に含まれます。
- **バグが発生したコミット**: 入力に情報がなく、特定できません。参考として、修正コミットは `57558bd35` です（完全な URL は入力に記載がありません）。
