## 課題概要

マルチスレッドステップの並行数が何によって決まるのかを、リファレンスドキュメントとJavadocに明記した改善です（[#5657](https://github.com/spring-projects/spring-batch/issues/5657)）。変更はドキュメントとJavadocだけで、実行時の動作は変わりません。

### 発端となった質問

`ThreadPoolTaskExecutor` を次のように設定したところ、10個のワーカースレッドがすべてビジーのときに、ステップを実行しているスレッドまで処理を行うため、これを避けたいという質問でした。

```java
executor.setCorePoolSize(10);
executor.setMaxPoolSize(10);
executor.setQueueCapacity(0);
executor.setRejectedExecutionHandler(new ThreadPoolExecutor.CallerRunsPolicy());
```

この設定では、同時に処理されるアイテムが一時的に10個ではなく11個になることがあります。

**用語の補足**

- **拒否ポリシー**（`RejectedExecutionHandler`）：プールもキューも満杯で、エグゼキューターがタスクを受け入れられないときの扱いを決める設定です。
- **`CallerRunsPolicy`**：拒否されたタスクを、送信したスレッド自身で実行する拒否ポリシーです。
- **`queueCapacity=0`**：タスクをキューに溜めない設定です。全ワーカーがビジーなら、次のタスクはすぐに拒否されます。
- **`throttleLimit`**：以前のバージョンでステップの並行数を制限していた設定です。v5.0で非推奨になり、タスクエグゼキューター側で制限する方式が推奨されています。

### チャンク処理の流れ

質問では「チャンク処理タスク」と表現されていますが、エグゼキューターに送信される単位はチャンクではなく**アイテム**です。並行して実行されるのもアイテムの処理（`ItemProcessor`）だけで、読み込みと書き込みはステップを実行するスレッドが行います。

次の図は、質問の設定でタスクが拒否されたときの流れです。

```plantuml
@startuml
participant "ステップ実行スレッド" as Step
participant "ThreadPoolTaskExecutor\n(プール10 / キュー0)" as Executor
participant "ワーカースレッド\n(10個)" as Worker

Step -> Step : チャンク分のアイテムを読み込む
loop アイテムごとに1タスク
  Step -> Executor : タスクを送信
  alt 空きワーカーあり
    Executor -> Worker : タスクを渡す
    Worker -> Worker : アイテムを処理
  else 全ワーカーがビジー
    Executor -> Step : 拒否（CallerRunsPolicy）
    Step -> Step : 自スレッドでアイテムを処理\n（同時処理数が一時的に11）
  end
end
Step -> Step : 全タスクの完了を待機
Step -> Step : チャンクを書き込む
@enduml
```

## 原因

- **動作の理由**：ステップ自体には並行数を制限する仕組みがありません。並行数はエグゼキューターのプールサイズ、キュー容量、拒否ポリシーだけで決まります。ステップ実行スレッドがアイテムを処理したのも、ステップの判断ではなく `CallerRunsPolicy` の動作です。
- **ドキュメント上の問題**：この仕様がリファレンスドキュメントに記載されておらず、利用者が設定の影響を判断しにくい状態でした。

## 対応方針

[コミット d80550ac6eea](https://github.com/spring-projects/spring-batch/commit/d80550ac6eead637ee881456bb9fa0e6e3096d63) で、次の3ファイルに説明が追加されました。

- `scalability.adoc`：小節「Bounding the Concurrency of a Multi-threaded Step」を新設し、並行数の決まり方と設定例を記載しました。`SimpleAsyncTaskExecutor` が既定では並行スレッド数を制限しないという注記も加えています。
- `ChunkOrientedStepBuilder.java`：`ChunkOrientedStepBuilder` のタスクエグゼキューター設定メソッドのJavadocに、並行数を制限するのはエグゼキューターだけであることを追記しました。キュー容量をチャンクサイズ以上にすればタスクが拒否されないという例も示しています。
- `ChunkOrientedStep.java`：`ChunkOrientedStep` の `setTaskExecutor` のJavadocに、同じ趣旨の説明を追記しました（キュー容量の例はありません）。

### 設定ごとの動作

| 設定 | 上限に達したときの動作 | ステップ実行スレッドでのアイテム処理 | 注意点 | 出典 |
|---|---|---|---|---|
| `ThreadPoolTaskExecutor` + チャンクサイズ以上のキュー | キューで待つ | なし | エグゼキューターをステップ専用にすることが前提 | issue / diff |
| `SimpleAsyncTaskExecutor` + `setConcurrencyLimit(n)` | 空きが出るまで送信側が待つ | なし | スレッドを再利用せず、アイテムごとに生成する | issue / diff |
| ブロッキングする `RejectedExecutionHandler` | ワーカーが空くまで送信側が待つ | なし | ハンドラーの自作が必要 | issueのみ |
| `AbortPolicy`（既定） | `TaskRejectedException` が発生し、ステップが失敗する | なし | キュー容量が不足するとジョブの失敗につながる | diffのみ |
| `CallerRunsPolicy` | 送信側のスレッドで実行する | **あり** | 同時処理数がプールサイズより1つ多くなる | issue / diff |

`ThreadPoolTaskExecutor` は、コアスレッド、キュー、`maxPoolSize` までの追加スレッドの順にタスクを割り当て、すべて埋まると拒否します。スレッドが `corePoolSize` を超えて増えるのは**キューが満杯になってから**なので、キューが大きい場合、`maxPoolSize` だけを増やしても並行数は上がりません。

### 追加された設定例

並行数を4に制限し、タスクの拒否も起こさない例です。

```java
@Bean
public ThreadPoolTaskExecutor taskExecutor() {
    ThreadPoolTaskExecutor taskExecutor = new ThreadPoolTaskExecutor();
    taskExecutor.setCorePoolSize(4);
    taskExecutor.setMaxPoolSize(4);
    taskExecutor.setQueueCapacity(10); // チャンクサイズ以上にする
    taskExecutor.setThreadNamePrefix("spring_batch");
    return taskExecutor;
}
```

### どれを選ぶか

大量のアイテムを処理するステップでは、スレッドを再利用するプール型が出発点になります。`SimpleAsyncTaskExecutor` の並行数制限は同時に動くスレッド数を抑えるだけで、生成されるスレッドの総数は減りません。ただし最適な構成はジョブによって異なるため、実際に近い負荷で測定して決めることが推奨されています。

### 業務での確認ポイント

- キュー容量がチャンクサイズ以上か（チャンクサイズを増やすときは、キュー容量も見直す）
- 拒否ポリシーは何か（既定ならステップの失敗、`CallerRunsPolicy` ならプールサイズの超過が起こりうる）
- エグゼキューターをほかの処理と共有していないか
- `throttleLimit` に依存していないか（依存している場合は、エグゼキューター側の設定へ移す）

### issue本文とdiffの差分

主旨に矛盾はありませんが、次の違いがあります。

- ブロッキングする `RejectedExecutionHandler` はissueのコメントで紹介された方法で、今回追加されたドキュメントには含まれていません。その理由は入力からは分かりません。
- `AbortPolicy` でステップが失敗すること、`maxPoolSize` が効く条件、`throttleLimit` の非推奨時期（v5.0）は、diffで具体化された内容です。
- issueで予告されていたのはリファレンスの更新だけで、Javadocへの追記はdiffで確認できます。
- 設定例の数値は、issueがプール10とキュー `chunkSize`、diffがプール4とキュー10です。例の違いであり、矛盾ではありません。

なお、issueには `for: backport-to-6.0.x` ラベルが付いていますが、6.0.xへの反映が完了したかどうかは入力からは確認できません。
