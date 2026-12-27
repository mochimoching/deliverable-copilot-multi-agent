*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 00:33:13に生成されました）*

# afterChunkまたはafterWriteがチャンクのトランザクションをrollback-onlyのままにした場合にステップが完了してしまう

**Issue番号**: #5665
**状態**: closed | **作成者**: beyondwin | **作成日**: 2026-11-14
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5665

## 内容

**バグの説明**

[#5509](https://github.com/spring-projects/spring-batch/issues/5509) 以降、書き込み後にトランザクションがrollback-onlyになっているチャンクは、書き込み済みとしてカウントされるのではなく、ステップを失敗させるようになりました。このチェックは`ItemWriteListener#afterWrite`と`ChunkListener#afterChunk`より前に実行されますが、これらはどちらもチャンクのトランザクション内で呼び出されます。これらのいずれかがトランザクションをrollback-onlyのままにして正常にリターンすると、チャンクはロールバックされ、ステップは失敗を示すことなく、またアイテムをスキップとしてカウントすることもなく完了します。

リスナーは例外をスローしなくてもこの状態を引き起こす可能性があります。たとえば、`afterChunk`が、デフォルトでメソッドがトランザクショナルであるSpring Data JPAリポジトリを使って監査行を保存し、その保存が失敗して、リスナーが例外をキャッチする場合です。`ItemWriteListener`のJavadocでは、そこでトランザクショナルな処理を行わないことが推奨されており、`REQUIRES_NEW`を使えばこの問題は回避できます。この課題は、そのような使い方を動作させることについてのものではなく、それが起きたときに、リスナーが例外をスローした場合と同様に、ステップが完了するのではなく失敗するようにすることについてのものです。非推奨の`chunk(int, PlatformTransactionManager)`で構築されたステップは、`afterWrite`がこれを行うと、すでに`UnexpectedRollbackException`で失敗します。

アイテムが1、2、3、4、チャンクサイズが2で、リスナーが最初のチャンクでのみこれを行う場合は、次のようになります。

- 6.0.6および6.1.0-RC1: `COMPLETED`、行は3と4、読み取り件数4、書き込み件数4、コミット件数2、ロールバック件数0。
- main `899ccc33e`: `COMPLETED`、行は3と4、読み取り件数4、書き込み件数2、コミット件数1、ロールバック件数1。

同じことが、`afterWrite`の場合、フォールトトレラントではないステップの場合、並行ステップの場合（`afterWrite`）、および中間または最後のチャンクの場合にも発生します。スキップ可能な書き込み失敗の後にチャンクがスキャンされる際、スキャン対象のアイテムでリスナーがこれを行うと、そのアイテムは失われます。

代わりにステップが失敗するようにした場合、チャンクのトランザクション外でコミットされた書き込み（たとえば`REQUIRES_NEW`を使用するライターによるもの）は、再起動時に繰り返されます。これは、リスナーが例外をスローした場合にすでに起きていることです。

**環境**

Spring Batch 6.0.6、6.1.0-RC1、およびmain `899ccc33e`。Java 25。H2。

**再現手順**

1、2、3、4を対象とし、各アイテムをテーブルに挿入する、サイズ2のチャンク指向ステップに、次のリスナーを設定します。

```java
.listener(new ChunkListener<Integer, Integer>() {
	@Override
	public void afterChunk(Chunk<Integer> chunk) {
		if (chunk.getItems().contains(1)) {
			try {
				new TransactionTemplate(transactionManager).executeWithoutResult(status -> {
					throw new IllegalStateException("audit failed");
				});
			}
			catch (IllegalStateException ex) {
				// the listener handles its own error
			}
		}
	}
})
```

**期待される動作**

ステップが失敗します。再起動すると1、2、3、4が書き込まれます。

**最小限の完全な再現可能サンプル**

プルリクエスト内の`ChunkOrientedStepListenerRollbackOnlyIntegrationTests`。


## コメント

### コメント 1 by beyondwin (2026-11-14)

PR: [#5666](https://github.com/spring-projects/spring-batch/issues/5666)
