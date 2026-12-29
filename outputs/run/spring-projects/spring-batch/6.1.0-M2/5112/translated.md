*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 22:46:40に生成されました）*

# パフォーマンスと正確性のためにJdbcPagingItemReaderとJpaPagingItemReaderのCopyOnWriteArrayListをArrayListに置き換える

**Issue番号**: #5112
**状態**: closed | **作成者**: banseok1216 | **作成日**: 2025-11-27
**ラベル**: in: infrastructure, type: enhancement, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5112

## 内容

**バグの説明**

`JdbcPagingItemReader`と`JpaPagingItemReader`は、内部の`results`リストを`CopyOnWriteArrayList`として作成しています:

```java
if (results == null) {
    results = new CopyOnWriteArrayList<>();
} else {
    results.clear();
}
```

しかし、ページングリーダーは厳密にシングルスレッドです。
`AbstractPagingItemReader#doRead()`は、すでに内部ロックによってアクセスを直列化しています:

```java
this.lock.lock();
try {
    ...
} finally {
    this.lock.unlock();
}
```

`results`への並行アクセスは存在しないため、`CopyOnWriteArrayList`を使用しても利点はなく、不要な書き込みコストのオーバーヘッドが生じます。このユースケースでは通常の`ArrayList`で十分であり、より適切です。

これは機能的なバグではありませんが、現在のコレクションの選択は、リーダーの実際のアクセスパターンに合っていません。

**環境**


- Spring Batch バージョン: 6.0.0
- Java バージョン: Java 21

**期待される動作**
ページングリーダーはシングルスレッドで逐次的に動作するため、内部リストには`CopyOnWriteArrayList`ではなく`ArrayList`を使用するべきです。

## コメント

### コメント 1 by quaff (2025-12-05)

はい、これは改善ですが、呼び出されるのは`CopyOnWriteArrayList::addAll`だけなので、それほど悪くはありません。
