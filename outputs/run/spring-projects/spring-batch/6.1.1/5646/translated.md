*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:47:45に生成されました）*

# JdbcBatchItemWriterがPostgreSQLの::キャストと組み合わせた?プレースホルダーを拒否する

**Issue番号**: #5646
**状態**: closed | **作成者**: lim950808 | **作成日**: 2026-11-05
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5646

## 内容

**バグの説明**
`JdbcParameterUtils.countParameterPlaceholders`は、PostgreSQLの`::`キャスト演算子を名前付きパラメータとしてカウントします（`?::jsonb`は`?`と`:jsonb`になります）。その結果、`?`プレースホルダーをキャストと併用するSQLは、`JdbcBatchItemWriter`および`JdbcPagingItemReader`によって拒否されます:

```
InvalidDataAccessApiUsageException: You can't use both named parameters and classic "?" placeholders: INSERT INTO records (id, payload) VALUES (?, ?::jsonb)
```

**環境**
Spring Batch 6.0.xおよびmain、PostgreSQL。

**再現手順**
```java
new JdbcBatchItemWriterBuilder<Record>()
	.dataSource(dataSource)
	.sql("INSERT INTO records (id, payload) VALUES (?, ?::jsonb)")
	.itemPreparedStatementSetter((item, ps) -> {
		ps.setLong(1, item.id());
		ps.setString(2, item.payload());
	})
	.build();
```

where句が例えば`created::date = ?`であるページングリーダーでも、同じことが起こります。

**期待される動作**
Spring Frameworkの`NamedParameterUtils`と同様に、`::`が名前付きパラメータとして扱われないこと。
