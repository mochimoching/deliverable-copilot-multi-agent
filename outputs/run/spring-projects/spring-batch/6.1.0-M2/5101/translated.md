*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 22:01:41に生成されました）*

# JPAアイテムリーダー/ライターのsetEntityManagerFactoryを非推奨化

**Issue番号**: #5101
**状態**: closed | **作成者**: maequise | **作成日**: 2025-11-24
**ラベル**: in: core, type: enhancement, api: deprecation
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5101

## 内容

`JpaPagingItemReader`の新しいシグネチャは次のとおりです。

```java 
/**
 * Create a new {@link JpaPagingItemReader} instance.
 * @param entityManagerFactory the JPA entity manager factory.
 * @since 6.0
*/
public JpaPagingItemReader(EntityManagerFactory entityManagerFactory) {
	Assert.notNull(entityManagerFactory, "EntityManagerFactory must not be null.");
	this.entityManagerFactory = entityManagerFactory;
}
```

`JpaItemWriter`についても同様です。
```java
/**
 * Create a new {@link JpaItemWriter} instance.
 * @param entityManagerFactory the entity manager factory to use
 * @since 6.0
*/
public JpaItemWriter(EntityManagerFactory entityManagerFactory) {
	Assert.notNull(entityManagerFactory, "EntityManagerFactory must not be null");
	this.entityManagerFactory = entityManagerFactory;
}
```

nullではないファクトリーを受け取ることを想定しているため、フィールド`EntityManagerFactory entitiyManagerFactory`をfinalにし、このフィールドに関連付けられた`setter`を削除すべきです。

また、リーダー/ライターは処理中に`entityManagerFactory`を変更すべきではなく、元となる`entityManagerFactory`を変更する必要がある場合は、新しいものを定義すべきです。
