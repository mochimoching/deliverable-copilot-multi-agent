*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 16:31:11に生成されました）*

# ビルダーメソッド名の不整合: MultiResourceItemReaderBuilder.setStrict()

**Issue番号**: #5512
**状態**: closed | **作成者**: noojung | **作成日**: 2026-09-01
**ラベル**: in: infrastructure, type: enhancement, api: deprecation
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5512

## 内容

`MultiResourceItemReaderBuilder`は、strictモードの切り替えを`setStrict(boolean)`として公開しています:
```java
public MultiResourceItemReaderBuilder<T> setStrict(boolean strict) {
	this.strict = strict;
	return this;
}
```

しかし、Spring Batchの他のほぼすべてのビルダー（例: `FlatFileItemReaderBuilder`、`StaxEventItemReaderBuilder`、`JsonItemReaderBuilder`）は、setプレフィックスのない、fluentな`strict(boolean)`という命名規則を使用しています。

これは、ビルダーAPIの設計における不整合と思われます。

以下が私の提案です:
- 他のビルダーAPIと揃えるために、`MultiResourceItemReaderBuilder`に`strict(boolean)`を追加する。
- 後方互換性のために、`setStrict(boolean)`を非推奨にする。
