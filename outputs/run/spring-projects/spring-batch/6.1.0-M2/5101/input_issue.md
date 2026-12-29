# Deprecate `setEntityManagerFactory` in JPA item readers/writer

**Issue番号**: #5101
**状態**: closed | **作成者**: maequise | **作成日**: 2025-11-24
**ラベル**: in: core, type: enhancement, api: deprecation
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5101

## 内容

As the new signature of the JpaPagingItemReader is the following: 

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

The same apply to the JpaItemWriter: 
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

We should make the field `EntityManagerFactory entitiyManagerFactory` final as we expect to get a non-null factory and remove the `setter` associated to this field.

Also the reader/writer should not change of entityManagerFactory during the process, and we should define a new one if we need to change the source entityManagerFactory.
