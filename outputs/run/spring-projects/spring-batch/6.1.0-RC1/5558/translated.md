*（このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.6)によって2026年12月27日に生成されました）*

# ChunkOrientedStepでチャンクスキャン中の失敗後に再起動すると、チャンクの残りのアイテムがスキップされる

**Issue番号**: #5558
**状態**: closed | **作成者**: pius712 | **作成日**: 2026-09-26
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-RC1
**URL**: https://github.com/spring-projects/spring-batch/issues/5558

## 内容

**バグの説明**

`ChunkOrientedStep`がチャンクのスキャン中に失敗した場合（たとえば、スキャンされたアイテムの1つでスキップ上限を超えた場合）、ジョブを再起動しても、そのチャンクのうち失敗前に書き込まれなかったアイテムは処理されません。再起動されたステップはそのチャンクから何も読み込まずに正常に完了するため、それらのアイテムは通知されることなく失われます。

チャンクのスキャン中は、各アイテムがそれぞれ独自のトランザクションで再試行されます。それらのトランザクションのうちコミットされるものはそれぞれリーダーの`ItemStream#update`を呼び出しますが、その時点でリーダーはすでにチャンク全体を読み込んでいます。そのため、コミットされているのは失敗したアイテムより前のアイテムだけであるにもかかわらず、保存されるリーダーの状態は*チャンクの最後のアイテムより後*の位置になります。

Spring Batch 5では、`FaultTolerantStepBuilder`はリーダーのストリームを`ChunkMonitor`に登録していました。`ChunkMonitor`は、チャンクのスキャン中はリーダーの状態を更新せず、代わりにオフセット（`ChunkMonitor.OFFSET`）を保存していました。再起動時には、リーダーはチャンクの先頭に位置付けられ、スキャン済みのアイテムは読み込まれて破棄されるため、ジョブはそれらの直後から再開されました。`ChunkOrientedStep`にはこれに相当する仕組みがないため、`FaultTolerantStepBuilder`から移行したジョブにとってはリグレッションになります。

[#5493](https://github.com/spring-projects/spring-batch/issues/5493) のコミットには「a failure while scanning fails the step, so the job remains restartable」（スキャン中の失敗はステップを失敗させるため、ジョブは再起動可能なままである）と記載されていますが、実際には、再起動してもスキャンが停止した位置から再開されません。

**環境**

- Spring Batch 6.0.5、およびc15bfcea7時点の`main`
- Java 25、H2

**再現手順**

5アイテムからなる単一のチャンク、再起動可能なリーダー（状態を保存する任意のリーダー。例: `FlatFileItemReader`、`JdbcCursorItemReader`、または任意の`AbstractItemCountingItemStreamItemReader`）、アイテム`2`と`4`でスキップ可能な例外をスローして失敗するライター、そして`skipLimit(1)`を使用します。

```java
new ChunkOrientedStepBuilder<String, String>(jobRepository, 5)
	.reader(restartableReader) // items 1, 2, 3, 4, 5
	.writer(chunk -> {
		for (String item : chunk) {
			if (faultyItems.contains(item)) { // "2" and "4"
				throw new IllegalStateException("Simulated write error for item: " + item);
			}
			jdbcTemplate.update("INSERT INTO delivery (item_number) VALUES (?)", item);
		}
	})
	.transactionManager(transactionManager)
	.faultTolerant()
	.skip(IllegalStateException.class)
	.skipLimit(1)
	.build();
```

1. ジョブを実行します。チャンクの書き込みが失敗し、チャンクがスキャンされます。`1`は書き込まれ、`2`はスキップされ、`3`は書き込まれ、`4`でスキップ上限を超えてステップがFAILSとなります。アイテム`1`と`3`はコミットされます。保存されたリーダーの状態（`read.count`）は`5`です。
2. データを修正し（`faultyItems.clear()`）、ジョブを再起動します。

完全なテストケースは、リンクされたプルリクエスト（`ChunkOrientedStepScanModeRestartIntegrationTests`）で確認できます。

**期待される動作**

再起動はアイテム`3`の後から再開されます。アイテム`4`と`5`が書き込まれ、ジョブは`1, 3, 4, 5`が書き込まれた状態で完了します。これは、Spring Batch 5.2.4で同等の`FaultTolerantStepBuilder`の設定を使用した場合の動作です。

**実際の動作**

再起動されたステップはアイテムを1つも読み込まず（`readCount=0`）、ステータス`COMPLETED`で完了します。アイテム`4`と`5`は書き込まれることがなく、それらが失われたことを示すものは何もありません。


## コメント

### コメント 1 by fmbenhassine (2026-09-29)

これは妥当な課題です。報告していただきありがとうございます！

v5でテストしたところ、確かに動作が異なります。ただし、以下の記述は正確ではありません。

> the job completes with 1, 3, 4, 5 written. This is what Spring Batch 5.2.4 does
> （ジョブは1, 3, 4, 5が書き込まれた状態で完了します。これはSpring Batch 5.2.4の動作です）

v5では、出力は1, 3, 3, 4, 5になります。アイテム3が重複して書き込まれます。`ChunkMonitor.incrementOffset()`に到達するのは、スキャンされたアイテムの書き込みが成功した場合だけです。そのため、2をスキップしてもオフセットは進みません。オフセットは3ではなく2で終わり、再起動時には2回分の読み込みが再実行されて、3が2回書き込まれます。

つまり、v5と比較すると、これは重複から通知されないデータ損失へのリグレッションです。そして、オフセットのセマンティクスは元に戻すのではなく、修正すべきです（オフセットは、コミットされたアイテムではなく、読み込み位置を数えるべきです）。PR [#5559](https://github.com/spring-projects/spring-batch/issues/5559) は、その点で正しい方向に進んでいるようです。

次のリリースで修正を行う予定です。
