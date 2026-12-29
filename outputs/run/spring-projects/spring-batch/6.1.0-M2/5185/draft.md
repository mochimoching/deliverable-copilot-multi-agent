## 課題概要

Spring Integration を使わない非同期・並行処理用のクラスが、`spring-batch-core`ではなく`spring-batch-integration`に置かれている、という課題です（[#5185](https://github.com/spring-projects/spring-batch/issues/5185)）。

発端は、「[#5021](https://github.com/spring-projects/spring-batch/issues/5021) で導入された Local Chunking は`TaskExecutor`しか使わないのに、なぜ`spring-batch-integration`にあるのか」という質問でした。やり取りの中で、メンテナーが`AsyncItemProcessor`と`AsyncItemWriter`も同じ状況にあると説明し、後に3クラスの移動を検討する課題として再オープンされました。

### 対象となる機能

- **Local Chunking**: `ChunkTaskExecutorItemWriter`が、チャンクの処理を同じJVM内のワーカースレッドに渡す機能です。メッセージキュー経由で外部のワーカーに渡す Remote Chunking と違い、メッセージブローカーは不要です。
- **`AsyncItemProcessor`と`AsyncItemWriter`**: 組み合わせて使うクラスです。前者は処理を`TaskExecutor`に渡して`Future`（後で結果を取り出すための入れ物）を返し、後者がその`Future`から結果を取り出して、委譲先の`ItemWriter`に書き込みを任せます。

似た機能の配置を比べると、一貫性のなさが分かります。

| 機能 | 並行処理の単位 | 実行場所 | 変更前のモジュール |
|---|---|---|---|
| `ChunkOrientedStep`の`processChunkConcurrently`（[#4955](https://github.com/spring-projects/spring-batch/issues/4955)） | アイテム | 同一JVM内のスレッド | `spring-batch-core` |
| `AsyncItemProcessor` / `AsyncItemWriter` | アイテム | 同一JVM内のスレッド | `spring-batch-integration` |
| Local Chunking（`ChunkTaskExecutorItemWriter`） | チャンク | 同一JVM内のスレッド | `spring-batch-integration` |
| Remote Chunking | チャンク | 外部のワーカー | `spring-batch-integration` |

### 利用者への影響

1つのJVM内で処理を並行化したいだけでも、`spring-batch-integration`とそのすべての推移的依存関係（依存先のライブラリがさらに必要とし、間接的に取り込まれるライブラリ）を抱えることになります。

## 原因

不具合ではなく、v6 開発時の設計判断によるものです。メンテナーは次の2案を検討し、選択肢2を採用しました。

| 選択肢 | 内容 |
|---|---|
| 1 | `AsyncItemProcessor`と`AsyncItemWriter`を`core`に移し、Local Chunking も`core`に導入する |
| 2（採用） | 両クラスを`integration`に残し、Local Chunking も`integration`に導入する |

狙いは、利用者がフレームワークの動作をカスタマイズするための非同期処理APIを、1つのモジュールにまとめることでした。メンテナーは`spring-batch-integration`を、Spring Integration 専用ではなく、一般的な統合パターンを扱うモジュールと捉えていたとも説明しています。

その後、メンテナーは「おそらく選択肢1を採用すべきだった」と振り返り、選択肢1を検討するために issue を再オープンしました。

## 対応方針

PR [#5409](https://github.com/spring-projects/spring-batch/pull/5409) の diff では、3クラスの実装を`spring-batch-core`に置き、`spring-batch-integration`側の旧クラスは非推奨として残しています。

### クラスの移動

移動先のパッケージは、いずれも`org.springframework.batch.core.step.item`です。クラス名は変わりません。

| クラス | 旧パッケージ（非推奨） |
|---|---|
| `AsyncItemProcessor` | `org.springframework.batch.integration.async` |
| `AsyncItemWriter` | `org.springframework.batch.integration.async` |
| `ChunkTaskExecutorItemWriter` | `org.springframework.batch.integration.chunk` |

旧クラスは、新クラスを継承してコンストラクタだけを持つ薄いクラスになり、`@Deprecated(since = "6.0.4")`が付きました。

```plantuml
@startuml
package "spring-batch-core\norg.springframework.batch.core.step.item" {
  class "AsyncItemProcessor" as CoreProcessor
  class "AsyncItemWriter" as CoreWriter
  class "ChunkTaskExecutorItemWriter" as CoreChunkWriter
}

package "spring-batch-integration" {
  class "integration.async.AsyncItemProcessor" as OldProcessor <<Deprecated>>
  class "integration.async.AsyncItemWriter" as OldWriter <<Deprecated>>
  class "integration.chunk.ChunkTaskExecutorItemWriter" as OldChunkWriter <<Deprecated>>
}

CoreProcessor <|-- OldProcessor
CoreWriter <|-- OldWriter
CoreChunkWriter <|-- OldChunkWriter
@enduml
```

あわせて、リファレンスの`asynchronous-processing.adoc`では、XML 設定例2か所の`class`属性を新しいパッケージ名に変更しています。`core`側には3クラスのテストも追加されました。

### `ChunkTaskExecutorItemWriter`の内部変更

`AsyncItemProcessor`と`AsyncItemWriter`の処理内容は移動前と同じですが、`ChunkTaskExecutorItemWriter`は内部実装も変わっています。

- **`integration`側のクラスへの依存を解消**: 以前は`ChunkRequest`／`ChunkResponse`と`ChunkProcessorChunkRequestHandler`を経由していましたが、`ChunkProcessor`を直接呼ぶようになりました。例外発生時に`StepContribution`を失敗扱いにする処理も、このクラス自身が持ちます。
- **ステップ開始時の初期化を追加**: `beforeStep`で、前回の結果を保持する`responses`などをクリアします。同じインスタンスを複数のステップ実行で使い回しても、前回の結果が次の集計に混ざらなくなると考えられます。

ワーカーに処理を渡し、`afterStep`で結果を待って集計する基本の流れは変わりません。

```plantuml
@startuml
participant "Step" as Step
participant "ChunkTaskExecutorItemWriter" as Writer
participant "TaskExecutor\n(ワーカースレッド)" as Executor
participant "ChunkProcessor" as Processor

Step -> Writer : beforeStep(stepExecution)
Writer -> Writer : 前回の responses をクリア
loop チャンクごと
  Step -> Writer : write(chunk)
  Writer -> Executor : execute(FutureTask)
  Executor -> Processor : process(chunk, contribution)
end
Step -> Writer : afterStep(stepExecution)
Writer -> Writer : 全 Future の完了を待つ
Writer -> Writer : 書き込み件数・スキップ件数などを集計
Writer --> Step : ExitStatus
@enduml
```

### アップグレード時の作業

旧クラスが残るため、既存のコードは当面そのまま使える見込みですが、非推奨の警告が出ます。この変更を含むバージョンに上げたら、次の対応を検討してください。

1. Java コードの import を新しいパッケージに変更する。
2. XML でBeanを定義している場合は、`class`属性の完全修飾名を変更する。文字列での指定なので、コンパイル時の非推奨警告では気付けません。
3. Remote Chunking など、ほかの`spring-batch-integration`の機能を使っていなければ、依存関係から外せるか確認する。

```java
// 変更前
import org.springframework.batch.integration.async.AsyncItemProcessor;

// 変更後
import org.springframework.batch.core.step.item.AsyncItemProcessor;
```

### issue 本文と diff の齟齬・未確認点

- **機能への影響**: issue のコメントでは「機能への影響はなく、import 文が変わるだけ」（integration モジュールのAPIを使っている場合を除く）とされています。実際に`ChunkTaskExecutorItemWriter`はこの例外に当たり、内部実装の変更と`beforeStep`での初期化の追加がありました。
- **移動の方法**: issue では「移動」とされていますが、diff では旧クラスを非推奨として残す段階的な移行になっています。削除時期は示されていません。
- **対象バージョン**: マイルストーンは 6.1.0-M2 ですが、非推奨の表記は`since 6.0.4`です。issue には 6.0.4 への取り込みを求めるコメントがあるものの返信はなく、6.0.4 に含まれるかは確認できません。
- **確認範囲**: 入力の diff は文字数制限により途中で切れています。以降にある変更の内容と、PR がマージされたかどうかは確認できていません。
