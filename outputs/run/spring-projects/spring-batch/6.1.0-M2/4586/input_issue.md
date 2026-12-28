# Add schema locations to DatabaseType to prevent typos in the metadata tables string path

**Issue番号**: #4586
**状態**: closed | **作成者**: spring0913 | **作成日**: 2024-05-05
**ラベル**: type: feature, in: core, related-to: ddl-scripts
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/4586

## 内容

From the [#4252](https://github.com/spring-projects/spring-batch/issues/4252), I realized that I had to use addScript to create the metadata table when using an In-memory database in Spring Boot 3.0 / Spring Batch 5.0.

I think it is better to use static variables to prevent typos in the metadata table creation script path string.

After I create PR about this(schema-h2), if it is approved, I would like to add static variables to the other databases as well.

**AS-IS**
``` java
@Bean
public DataSource dataSource() {
    return new EmbeddedDatabaseBuilder()
		.addScript("/org/springframework/batch/core/schema-h2.sql")
		.build();
}
```

**TO-BE**
``` java
@Bean
public DataSource dataSource() {
    return new EmbeddedDatabaseBuilder()
		.addScript(DatabaseResource.SCHEMA_H2)
		.build();
}
```


## コメント

### コメント 1 by injae-kim (2024-05-06)

Fix PR: https://github.com/spring-projects/spring-batch/pull/4587

### コメント 2 by fmbenhassine (2025-11-14)


> **TO-BE**

```java
@Bean
public DataSource dataSource() {
    return new EmbeddedDatabaseBuilder()
		.addScript(DatabaseResource.SCHEMA_H2)
		.build();
}
```

Would it make sense to add this information in the existing `DatabaseType` enum instead of creating a new one `DatabaseResource`? This would make the information about supported databases and their corresponding schemas centralized in one place (which is easier to use and maintain). I am thinking about a new field named `productSchema` next to `productName` in `DatabaseType`.  What do you think?
