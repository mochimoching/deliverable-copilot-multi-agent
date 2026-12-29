## 課題概要

Apache Derbyプロジェクトの引退を受けて、Spring BatchのDerbyサポートを非推奨にする課題です（[#5254](https://github.com/spring-projects/spring-batch/issues/5254)）。**Derbyサポートは6.1.0で非推奨となり、7.0.0で削除される予定です。** 6.1.0の変更は非推奨の明示が中心で、diff上、Derby対応の処理は削除されていません。

**Apache Derbyとは**: Java製のリレーショナルデータベースで、アプリケーションに組み込んで動かすこともできます。

[Apache Derbyプロジェクトサイト](https://db.apache.org/derby/)によると、開発者の投票により、2025-10-10にプロジェクトの引退が決まりました。最後のリリースは2023-11-14で、今後のリリースやバグ修正はありません。issueでは、次のプロジェクトもDerbyサポートを削除する予定だと紹介されています。

- Spring Framework: [spring-framework#36042](https://github.com/spring-projects/spring-framework/issues/36042)
- Spring Boot: [spring-boot#48567](https://github.com/spring-projects/spring-boot/issues/48567)

### サポート状況の変化

```plantuml
@startuml
[*] --> Supported
state "サポート中" as Supported
state "非推奨\n（処理は残る）" as Deprecated
state "削除（予定）" as Removed

Supported --> Deprecated : 6.1.0
Deprecated --> Removed : 7.0.0（予定）
Removed --> [*]
@enduml
```

### 利用者への影響

| 利用状況 | 影響と必要な対応 |
|---|---|
| ジョブリポジトリにDerbyを使用 | 7.0.0より前に、サポートされる別のデータベースへの移行を計画する |
| Derbyのテーブルをページング方式で読み込んでいる | 同様に移行を計画する |
| `DatabaseType.DERBY`や`DerbyPagingQueryProvider`をコードで直接参照 | 上記に加え、コンパイル時に`removal`警告の対象になる |
| Derbyを使っていない | 対応不要 |

- **ジョブリポジトリ**: ジョブやステップの実行状態などのメタデータを保存する場所です。再実行の判断にも使われます。
- **`PagingQueryProvider`**: データをページ単位で読むためのSQLを、データベースごとの方言に合わせて生成する部品です。`DerbyPagingQueryProvider`はそのDerby用の実装です。

データベースタイプを文字列で指定している場合や自動判定に任せている場合は、自分のコードに非推奨APIへの参照が現れません。そのため、コンパイル時の警告だけでは影響に気づけない可能性があります。

## 原因

Spring Batchの不具合ではなく、サポート対象であるApache Derbyの開発終了が原因です。Derbyは読み取り専用の状態になり、新しいバグの登録もできません。修正もリリースも見込めないため、issueでは、まずDerbyサポートを非推奨にし、その後削除することが提案されました。

## 対応方針

メンテナーは、6.1でDerbyサポートを削除予定として非推奨にし、v7.0で削除する予定だと回答しています。これに沿った変更が[コミット dc47995](https://github.com/spring-projects/spring-batch/commit/dc479959701d468f837c8ce4990db9c273bd01eb)で行われました。

### 変更内容

| 分類 | 対象 | 内容 |
|---|---|---|
| 非推奨化 | `DatabaseType` | 列挙定数`DERBY`に`@Deprecated(since = "6.1.0", forRemoval = true)`を付与 |
| 非推奨化 | `DerbyPagingQueryProvider` | クラスに同じアノテーションを付与 |
| 警告の抑制 | `JdbcPagingItemReaderBuilder` | `determineQueryProvider`メソッドに`@SuppressWarnings("removal")`を付与 |
| 警告の抑制 | `DefaultDataFieldMaxValueIncrementerFactory` | `getIncrementer`メソッドに同上 |
| 警告の抑制 | `SqlPagingQueryProviderFactoryBean` | クラスに同上 |
| ドキュメント | `configuring-repository.adoc` | データベースタイプ`derby`の非推奨と、別のデータベースへの移行計画を促す警告を追記 |
| ドキュメント | `database.adoc` | `DerbyPagingQueryProvider`の非推奨と削除予定を追記 |
| ドキュメント | `schema-appendix.adoc` | `schema-derby.sql`、`schema-drop-derby.sql`、Derby用の移行スクリプトも同時に削除されることを追記 |

- `forRemoval = true`は、将来削除されることを示す指定です。コンパイラは通常の非推奨警告とは別の`removal`警告を出します。
- 非推奨になった2つのAPIのJavadocには、代替なし（with no replacement）と明記されています。別のクラスへの置き換えではなく、データベース自体の移行が必要です。
- `@SuppressWarnings("removal")`は、Spring Batch内部に残るDerby参照の警告を抑えるためのもので、動作は変わりません。

### 利用者が行うこと

1. **Derbyの使用箇所を確認する**: ジョブリポジトリの接続先、データベースタイプの指定（`derby`／`DERBY`）、`DerbyPagingQueryProvider`の参照、`schema-derby.sql`などのDerby用スクリプトの利用を調べます。
2. **7.0.0へ上げる前に移行を計画する**: 6.1系へのアップグレードを、移行準備の機会にするとよいでしょう。なお、ドキュメントに特定の移行先の推奨や具体的な手順は示されていません。

### issue本文とdiffの整合性

「6.1で非推奨、7.0で削除予定」という方針は両者で一致しており、実質的な齟齬はありません。補足は次の2点です。

- 非推奨にするAPIや削除予定のスクリプトの範囲はissueに記載がなく、diffで具体化されています。
- issueのラベルは`in: core`ですが、diffのJavaコードの変更は`spring-batch-infrastructure`モジュールにあります。
