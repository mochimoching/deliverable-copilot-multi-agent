*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 22:59:46に生成されました）*

# リモートチャンキングのマネージャーステップで書き込み件数が2倍になる (ChunkMessageChannelItemWriter)

**Issue番号**: #5606
**状態**: closed | **作成者**: fmbenhassine | **作成日**: 2026-10-16
**ラベル**: type: bug, in: integration, status: for-internal-team
**マイルストーン**: 6.1.0
**URL**: https://github.com/spring-projects/spring-batch/issues/5606

## 内容

リモートチャンキングのマネージャーステップ(アイテムライターが `ChunkMessageChannelItemWriter` であるステップ)では、ステップ実行の書き込み件数が、実際に書き込まれたアイテム数の2倍になります。これは、`ChunkOrientedStep` ベースのマネージャーステップだけでなく、`RemoteChunkingManagerStepBuilder` によって作成される `TaskletStep` にも当てはまります(後述の「影響を受けるバージョン」を参照)。

書き込み件数は、同じアイテムに対して2回加算されます。

1. マネージャーステップは、`ChunkMessageChannelItemWriter#write` が戻るとすぐに書き込み件数を加算します。`ChunkOrientedStep` はチャンクサイズの分だけ加算し(`contribution.incrementWriteCount(chunk.size())`)、`RemoteChunkingManagerStepBuilder` によって作成される `TaskletStep` が使用する `FaultTolerantChunkProcessor` は出力の数だけ加算します。この時点では、チャンクはワーカーに送信されただけです。
2. `ChunkMessageChannelItemWriter#afterStep` では、ワーカーから返された contribution(それぞれ独自の書き込み件数を保持しています)が `stepExecution.apply(contribution)` で適用され、その書き込み件数がさらに加算されます。

**再現方法**

`RemoteChunkingManagerBuilder` で構築したマネージャーステップと、すべてのアイテムを書き込む `ChunkProcessorChunkRequestHandler` でシミュレートしたワーカーを使用します。

```java
ChunkOrientedStep<String, String> step = new RemoteChunkingManagerBuilder("managerStep", jobRepository)
	.inputChannel(inputChannel)
	.outputChannel(outputChannel)
	.<String, String>chunk(2)
	.reader(new ListItemReader<>(items))
	.transactionManager(transactionManager)
	.build();
step.execute(stepExecution);
```

`main` での結果(すべての実行が `COMPLETED` で、すべてのアイテムがワーカーによって1回だけ書き込まれています):

| アイテム数 | チャンクサイズ | `readCount` | 期待される `writeCount` | 実際の `writeCount` |
|-------|------------|-------------|-----------------------|---------------------|
| 5     | 2          | 5           | 5                     | **10**              |
| 9     | 2          | 9           | 9                     | **18**              |
| 9     | 3          | 9           | 9                     | **18**              |

実際の書き込み件数は、1から12までのすべてのアイテム数、およびチャンクサイズ2と3において、アイテム数のちょうど2倍でした。ワーカーが書き込み件数を手動で加算する場合も、`ItemWriter` を指定した `DefaultChunkProcessor` を使用する場合も、結果は同じです。ワーカーの contribution の合計はアイテム数と一致するため(例: アイテム数9、チャンクサイズ2の場合は 2+2+2+2+1)、余分な件数はマネージャー側に由来します。

**影響を受けるバージョン**

`main`(6.1.0-SNAPSHOT)および `6.0.x`(6.0.6-SNAPSHOT)で再現しました。

`RemoteChunkingManagerBuilder` は 6.1 で新しく追加されたものであるため、`6.0.x` では、同じワーカーと同じアイテム数を使って、別の2つのマネージャーステップに対して実行しました。どちらもアイテム数のちょうど2倍になりました(例: チャンクサイズ2の場合、5アイテムで10、9アイテムで18)。

- `RemoteChunkingManagerStepBuilder` で作成した `TaskletStep`
- アイテムライターとして `ChunkMessageChannelItemWriter` を手動で組み込んだ `ChunkOrientedStep`

6.0 より前のバージョンは確認していません。

**考えられる修正**

`ChunkTaskExecutorItemWriter` は、すでに同じ状況に対処しています。`afterStep` でタスクの contribution を適用する前に、書き込み件数をリセットしています。`ChunkMessageChannelItemWriter#afterStep` でも同じようにすれば、マネージャー側ではアイテムが書き込み済みとしてカウントされなくなります。

なお、失敗したチャンクや部分的に処理されたチャンクの書き込み件数は、ワーカーが実際に書き込んだ内容を反映する必要があります。そのため、修正ではワーカーの contribution を信頼できる唯一の情報源として維持する必要があります。
