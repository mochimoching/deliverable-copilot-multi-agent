*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:55:36に生成されました）*

# マルチスレッドステップの並行数をタスクエグゼキューターがどのように制限するかをドキュメント化

**Issue番号**: #5657
**状態**: closed | **作成者**: gpehh | **作成日**: 2026-11-08
**ラベル**: in: documentation, type: enhancement, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5657

## 内容

`ThreadPoolTaskExecutor`の10個のワーカースレッドがすべてビジー状態のときに、メイン/ステップ実行スレッドがチャンク処理タスクを実行しないようにするには、どうすればよいでしょうか？ワーカースレッドのいずれかが利用可能になるまで送信側スレッドを待機させ、チャンク処理が常に設定済みのワーカースレッドによって実行されるようにすることはできますか？

executor.setCorePoolSize(10);
executor.setMaxPoolSize(10);
executor.setQueueCapacity(0);
executor.setRejectedExecutionHandler(new ThreadPoolExecutor.CallerRunsPolicy()); 

## コメント

### コメント 1 by fmbenhassine (2026-11-25)

ご質問ありがとうございます。これはステップが決定していることではなく、エグゼキューターに設定されている拒否ポリシーの動作です。

`CallerRunsPolicy`は、受け入れられないタスクを、それを送信したスレッドで実行します。`queueCapacity`が`0`に設定されていて、すべてのワーカーがビジー状態の場合、余分なタスクはすべて拒否され、ステップを実行しているスレッドによって実行されます。そのため、処理中のアイテムが一時的に10個ではなく11個になることがあります。

各チャンクについて、ステップはアイテムごとに1つのタスク（最大で`chunkSize`個のタスク）を送信し、そのすべてを待機してから、書き込みを行います。エグゼキューター上で実行されるのはアイテムの処理のみです。ステップ自体にはスロットリングの仕組みはありません。`throttleLimit`は、タスクエグゼキューター側で並行数を制限する方式を推奨する形で非推奨になりました。そのため、並行スレッド数はエグゼキューターのプールサイズ、キュー容量、拒否ポリシーによって制御されます。

アイテムが常に設定済みのワーカーによって処理されるようにするには、次の方法があります。

1. **チャンクのタスクを保持できるキューを使用する。** 何も拒否されないため、ポリシーが適用されることはありません。

   ```java
   executor.setCorePoolSize(10);
   executor.setMaxPoolSize(10);
   executor.setQueueCapacity(chunkSize); // at least the chunk size
   ```

2. **並行数の制限を設定した`SimpleAsyncTaskExecutor`を使用する。** 送信側スレッドは、スロットが空くまでブロックされます。

```java
SimpleAsyncTaskExecutor executor = new SimpleAsyncTaskExecutor("spring_batch");
executor.setConcurrencyLimit(10);
```
                                                                                                                                     
3. プールはそのままにして、`CallerRunsPolicy`の代わりにブロッキングする`RejectedExecutionHandler`を使用し、送信側スレッドを待機させる。`queueCapacity`が0の場合、`put`はワーカーがアイドル状態になり次第、タスクをそのワーカーに渡します。

```java
executor.setRejectedExecutionHandler((task, pool) -> {
    try {
        pool.getQueue().put(task);
    }
    catch (InterruptedException ex) {
        Thread.currentThread().interrupt();
        throw new RejectedExecutionException("Interrupted while waiting for a worker thread", ex);
    }
});
```

これらの設定を検証したところ、いずれもステップのスレッドでアイテムを処理することはなく、並行数がプールサイズを超えることもありませんでした。

現在、リファレンスドキュメントにはこれらについての記載が一切ありません。そのため、*Multi-threaded Step*セクションを明確化し、エグゼキューターのプールサイズ、キュー容量、拒否ポリシーがステップの並行数をどのように制限するかを説明するようにします。

### コメント 2 by gpehh (2026-11-25)

ありがとうございます

### コメント 3 by gpehh (2026-11-25)

詳細な説明と、ステップおよびエグゼキューターの設定に関する内部の仕組みを明確にしていただき、本当にありがとうございます。これらの例を加えてリファレンスドキュメントを更新していただけると、とても役立ちます。

Spring Batch 5からSpring Batch 6への移行パスについてお聞きします。現在v5で`SimpleAsyncTaskExecutor`を`.throttleLimit(N)`と併用しているアプリケーションの場合、実行時のパフォーマンスとリソース効率の観点から（特に数百万件のレコードを処理する大量処理のジョブにおいて）、v6の3つの選択肢のうちどれをベストプラクティスとして推奨しますか？

スレッド生成のオーバーヘッドとGC負荷の観点では、`setQueueCapacity(chunkSize)`を設定した`ThreadPoolTaskExecutor`は、`setConcurrencyLimit(N)`を設定した`SimpleAsyncTaskExecutor`よりも大幅に有利なのでしょうか？

Spring Batchの内部構造と本番ワークロードに関するご経験から、高スループットのバッチ処理にはこれらのアプローチのうちどれを優先することを推奨しますか？また、どのような条件であれば、一方が他方より適していると言えるでしょうか

### コメント 4 by fmbenhassine (2026-11-25)

簡潔に答えると、場合によります。ただし、この用途には、私たちは常にプール型のタスクエグゼキューターを推奨してきました。

ステップはアイテムごとに1つのタスクを送信するため、数百万件のレコードがある場合、ワーカースレッドを取得するコストが数百万回発生します。`SimpleAsyncTaskExecutor`のJavadocには、この点が明記されています: *「この実装はスレッドを再利用しません！特に、短時間で終わるタスクを大量に実行する場合は、代わりにスレッドプーリングを行うTaskExecutor実装を検討してください。」* つまり、これを使用するとアイテムごとに1つのプラットフォームスレッドが作られることになり、並行数の制限は同時に実行される数を制限するだけで、生成される数は制限しません。

専用のエグゼキューターで大量処理のジョブを実行する場合、私ならプール型の構成から始めます。ただし、繰り返しになりますが、これは場合によるため、最善の進め方は各アプローチのパフォーマンスを実際に測定することです。

### コメント 5 by gpehh (2026-11-25)

詳細な回答と知見を本当にありがとうございます。私たちは中核インフラストラクチャ全体でSpring Batchを積極的に活用しているため、ご助言に大変感謝しています。また、お会いできてうれしいです！ :) @fmbenhassine 

### コメント 6 by fmbenhassine (2026-11-25)

こちらこそお会いできてうれしいです、@gpehh さん！お役に立ててうれしいですし、中核インフラストラクチャ全体でSpring Batchを積極的に活用されていると伺えてうれしく思います！
