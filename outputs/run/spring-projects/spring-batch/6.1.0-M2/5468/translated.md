*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:41:32に生成されました）*

# チャンク指向ステップで@OnChunkErrorが一度も呼び出されない

**Issue番号**: #5468
**状態**: closed | **作成者**: benelog | **作成日**: 2026-07-28
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5468

## 内容

**バグの説明**

チャンク指向ステップで`@OnChunkError`が一度も呼び出されません。

`ChunkOrientedStepBuilder#listener(Object)`は`@OnChunkError`をスキャンし、それに対するリスナープロキシを構築しますが、`StepListenerMetaData`にはこのアノテーションのエントリがありません。プロキシは登録されるもののコールバックは決して紐付けられないため、メソッドは黙ってスキップされます。例外はスローされず、警告もログに出力されません。

同じクラスの`@BeforeChunk`と`@AfterChunk`は動作するため、この欠落は見落としやすくなっています。

**環境**

* Spring Batch 6.0.4
* Spring Boot 4.1.0
* Java 17

**再現手順**

最小限の再現プロジェクト: https://github.com/benelog/spring-batch-practice/tree/main/issue-chunk-error-listener

```java
public class AnnotatedChunkListener {

	@BeforeChunk
	public void beforeChunk(Chunk<Integer> chunk) { ... }

	@AfterChunk
	public void afterChunk(Chunk<Integer> chunk) { ... }

	@OnChunkError                                       // never called
	public void onChunkError(Exception exception, Chunk<Integer> chunk) { ... }
}
```

このリスナーは、2番目のチャンクでライターが例外をスローするチャンク指向ステップに、`listener(Object)`で登録されています。

```bash
./gradlew bootRun
```

実際の出力:

```text
[DIAG] ChunkListener interface    = [interface:beforeChunk, interface:afterChunk, interface:beforeChunk, interface:onChunkError]
[DIAG] @OnChunkError              = [annotation:beforeChunk, annotation:afterChunk, annotation:beforeChunk]
[DIAG] @AfterChunkError (5.x)     = []
```

**期待される動作**

```text
[DIAG] @OnChunkError              = [annotation:beforeChunk, annotation:afterChunk, annotation:beforeChunk, annotation:onChunkError]
```

同じ期待値を、再現プロジェクト内のJUnitテストでも検証しています（`./gradlew test`）。2つの対照テストは成功し、この課題に対する2つのテストは失敗します。

**根本原因**

`StepListenerMetaData`（6.0.4）には`OnChunkError`の定数がありません。`AFTER_CHUNK_ERROR`は、依然として非推奨の`ChunkListener#afterChunkError(ChunkContext)`にマッピングされています。

```java
BEFORE_CHUNK("beforeChunk", "before-chunk-method", BeforeChunk.class, ChunkListener.class, Chunk.class),
AFTER_CHUNK("afterChunk", "after-chunk-method", AfterChunk.class, ChunkListener.class, Chunk.class),
AFTER_CHUNK_ERROR("afterChunkError", "after-chunk-error-method", AfterChunkError.class, ChunkListener.class,
		ChunkContext.class),
// no entry for OnChunkError
```

`AbstractListenerFactoryBean#getObject`はこれらの定数を反復処理するため、返されるプロキシでは`onChunkError(Exception, Chunk)`に何もバインドされていません。`ChunkOrientedStep`が呼び出すのは`onChunkError(Exception, Chunk)`だけであり、非推奨の`afterChunkError(ChunkContext)`を呼び出すのは`TaskletStep`だけです。

`@BeforeChunk` / `@AfterChunk`は#4961で`Chunk`のシグネチャに移行され、`@OnChunkError`は`void onChunkError(Exception, Chunk)`と記載されたjavadocとともに6.0で追加されました。メタデータのエントリは、この両方の変更から漏れたようです。

`@AfterChunkError`は、これとは別の、より小さな欠落です。`ChunkOrientedStepBuilder#listener(Object)`はこのアノテーションをまったくスキャンしないため、このアノテーションだけを持つクラスでは何も登録されません。

**修正案**

欠落している定数を追加します。

```java
ON_CHUNK_ERROR("onChunkError", "on-chunk-error-method", OnChunkError.class, ChunkListener.class,
		Exception.class, Chunk.class),
```

この件について、喜んでプルリクエストを提出します。

**影響**

アノテーションベースのチャンクエラーハンドラーは、コンパイルが通り、問題なく登録されますが、何も行いません。この方法で書かれたエラー通知、クリーンアップ、失敗カウンターは黙って失われます。また、ステップは失敗を通常どおり報告するため、リスナーに原因があることを示すものは何もありません。

**回避策**

`ChunkListener`を実装し、`onChunkError(Exception, Chunk)`をオーバーライドします。

**関連する課題**

* [#4961](https://github.com/spring-projects/spring-batch/issues/4961) / [#4969](https://github.com/spring-projects/spring-batch/issues/4969) — `@BeforeChunk` / `@AfterChunk`が、ドキュメントの記載どおり`Chunk`を受け取るように修正されました。`AFTER_CHUNK_ERROR`はその変更では移行されませんでした。
* [#5297](https://github.com/spring-projects/spring-batch/issues/5297) — `SimpleStepBuilder`での、`ChunkContext`パラメータを持つ`@AfterChunkError`。経路は異なります。あちらは`IllegalArgumentException`をスローしますが、こちらは黙って失敗します。
* [#5226](https://github.com/spring-projects/spring-batch/issues/5226) — 6.xで、`ItemReader`上の`ChunkListener`コールバックが呼び出されない。


## コメント

### コメント 1 by benelog (2026-07-28)

この件のプルリクエストを提出しました: [#5469](https://github.com/spring-projects/spring-batch/issues/5469)

### コメント 2 by fmbenhassine (2026-08-26)

これは妥当な課題です。報告とサンプルの提供をありがとうございます！

修正を次のリリースに予定しました。
