*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 21:57:06に生成されました）*

# MultiResourceItemReaderBuilderでパターンを使用したリソースの場所の指定をサポート

**Issue番号**: #5056
**状態**: closed | **作成者**: benelog | **作成日**: 2025-10-28
**ラベル**: in: infrastructure, type: feature
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5056

## 内容

`MultiResourceItemReaderBuilder`では現在、`resources(Resource[])`メソッドを使ってリソースを設定できます。

```java
return new MultiResourceItemReaderBuilder<User>()
    .delegate(fileReader)
    .resources(new Resource[] { r1, r2, r3, r4 })
    .name("multiFileReader")
    .build();
```

多くの場合、複数のファイルをパターンで指定する必要があります。
これは、`PathMatchingResourcePatternResolver`クラスを使って手動で実現できます。

```java
var resourcePatternResolver = new PathMatchingResourcePatternResolver();
Resource[] resources = resourcePatternResolver.getResources("file:/home/logs/*.csv");

return new MultiResourceItemReaderBuilder<User>()
    .delegate(fileReader)
    .resources(resources)
    .name("multiFileReader")
    .build();
```

しかし、`MultiResourceItemReaderBuilder`自体がリソースパターンを直接受け取れると、より便利です。
Spring Frameworkの以前のXMLベースの設定では、パターンで定義されたリソース配列は`PathMatchingResourcePatternResolver`によって自動的に解決されていました。
こうした背景を踏まえると、ビルダーAPIでも同様の機能を提供するのが自然に感じられます。

このユースケースをサポートするために、`MultiResourceItemReaderBuilder.resourcesPattern(String)`のようなメソッドを追加することを提案したいと思います。

```java
return new MultiResourceItemReaderBuilder<User>()
    .delegate(fileReader)
    .filesPattern("/home/logs/*.csv")
    .name("multiFileReader")
    .build();
```

これは比較的シンプルな機能強化になると思われるため、チームがその必要性に同意していただけるなら、私自身が喜んでPull Requestを提出します。

## コメント

### コメント 1 by fmbenhassine (2026-09-16)

この機能リクエストを作成していただきありがとうございます。この改善には賛成ですが、新しいメソッドを導入するよりも、次のように`resources`メソッドをオーバーロードする方がよいと考えています。

```java
@Bean
public MultiResourceItemReader<User> multiResourceReader() {
	return new MultiResourceItemReaderBuilder<User>()
					.delegate(fileReader())
					.resources("file:/home/logs/*.csv")
					.build();
}
```

### コメント 2 by fmbenhassine (2026-09-16)

[#5071](https://github.com/spring-projects/spring-batch/issues/5071) で解決し、8ce6762a1c6dea6e30c5a78357ebc74112c29d31 で改良しました。
