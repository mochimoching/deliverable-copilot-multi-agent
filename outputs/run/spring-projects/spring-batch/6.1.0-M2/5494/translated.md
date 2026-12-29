*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 15:02:46に生成されました）*

# SkipListenerの契約とトランザクションスコープに関するリファレンスドキュメントを明確化

**Issue番号**: #5494
**状態**: closed | **作成者**: fmbenhassine | **作成日**: 2026-08-17
**ラベル**: in: documentation, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5494

## 内容

この件は当初 [#5436](https://github.com/spring-projects/spring-batch/issues/5436) で議論されました。`SkipListener`の契約は不完全であり、リファレンスドキュメントの[SkipListeners and Transactions](https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing/intercepting-execution.html#skipListenersAndTransactions)セクションは誤解を招くものになっています。

[ItemWriteListener#onWriteError](https://docs.spring.io/spring-batch/reference/api/org/springframework/batch/core/listener/ItemWriteListener.html#onWriteError(java.lang.Exception,org.springframework.batch.infrastructure.item.Chunk))や[ChunkListener#onChunkError](https://docs.spring.io/spring-batch/reference/api/org/springframework/batch/core/listener/ChunkListener.html#onChunkError(java.lang.Exception,org.springframework.batch.infrastructure.item.Chunk))のような他のリスナーでは、これらのメソッドがステップによって駆動されるトランザクションの一部として実行され、**そのトランザクションはまさにロールバックされようとしている**ことが明示的に記載されています。そのため、そこで呼び出されるトランザクション操作では、別のトランザクションを使用する必要があります。これは`SkipListener`でも同様です。このリスナーもチャンクのスキャン時に各トランザクション内で呼び出され、その間に、問題のあるアイテムに対応する特定のトランザクションはロールバックされます。したがって、スキップリスナーでは別のトランザクションを使用する必要があります（他のリスナーと一貫した動作）。

この課題は、このリスナーのAPI契約を明確化し、それに応じてリファレンスドキュメントを更新するためのものです。

cc @ctrung
