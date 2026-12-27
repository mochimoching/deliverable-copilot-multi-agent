# `JdbcBatchItemWriter` rejects `?` placeholders combined with a PostgreSQL `::` cast

**Issue番号**: #5646
**状態**: closed | **作成者**: lim950808 | **作成日**: 2026-11-05
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5646

## 内容

**Bug description**
`JdbcParameterUtils.countParameterPlaceholders` counts the `::` cast operator of PostgreSQL as a named parameter (`?::jsonb` gives `?` plus `:jsonb`). As a result, SQL that uses `?` placeholders together with a cast is rejected by `JdbcBatchItemWriter` and `JdbcPagingItemReader`:

```
InvalidDataAccessApiUsageException: You can't use both named parameters and classic "?" placeholders: INSERT INTO records (id, payload) VALUES (?, ?::jsonb)
```

**Environment**
Spring Batch 6.0.x and main, PostgreSQL.

**Steps to reproduce**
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

The same happens with a paging reader whose where clause is, for example, `created::date = ?`.

**Expected behavior**
`::` is not treated as a named parameter, as in `NamedParameterUtils` of Spring Framework.

