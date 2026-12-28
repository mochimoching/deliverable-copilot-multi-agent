# メタデータテーブルの文字列パスのタイプミスを防ぐため、DatabaseTypeにスキーマの場所を追加

**Issue番号**: #4586
**状態**: closed | **作成者**: spring0913 | **作成日**: 2024-05-05
**ラベル**: type: feature, in: core, related-to: ddl-scripts
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/4586

## 内容

[#4252](https://github.com/spring-projects/spring-batch/issues/4252) から、Spring Boot 3.0 / Spring Batch 5.0でインメモリデータベースを使用する場合、メタデータテーブルを作成するために`addScript`を使用しなければならないことに気づきました。

メタデータテーブル作成スクリプトのパス文字列のタイプミスを防ぐために、static変数を使用する方がよいと思います。

これ(schema-h2)に関するPRを作成した後、それが承認されれば、他のデータベースにもstatic変数を追加したいと考えています。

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

修正PR: https://github.com/spring-projects/spring-batch/pull/4587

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

新しく`DatabaseResource`を作成する代わりに、既存の`DatabaseType` enumにこの情報を追加するのは理にかなっているでしょうか？そうすれば、サポートされているデータベースとそれに対応するスキーマに関する情報が1か所に集約されます（その方が使いやすく、保守も容易です）。`DatabaseType`の`productName`の隣に、`productSchema`という名前の新しいフィールドを設けることを考えています。どう思いますか？
