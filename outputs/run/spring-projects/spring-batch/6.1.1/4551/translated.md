*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 21:42:58に生成されました）*

# メタデータテーブルのインデックス作成に関する推奨事項を改善

**Issue番号**: #4551
**状態**: closed | **作成者**: vpavic | **作成日**: 2024-02-15
**ラベル**: in: documentation, type: enhancement
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/4551

## 内容

リファレンスマニュアルの[_Recommendations for Indexing Metadata Tables_](https://docs.spring.io/spring-batch/reference/schema-appendix.html#recommendationsForIndexingMetaDataTables)セクションでは、Spring Batchのテーブルのインデックス作成に関するガイダンスが提供されています。しかし、これはSQL文のwhere句のみに焦点を当てたものです。外部キーへのインデックス作成は、結合を含むクエリの高速化に重要な役割を果たすため、外部キーも考慮すべきだと思われます。

PostgreSQLでは、[このような方法](https://wiki.postgresql.org/wiki/Unindexed_foreign_keys)でそうしたカラムを検出できます。

## コメント

### コメント 1 by wondywang (2025-01-16)

どなたかがMySQLまたはOracle向けの最適な解決策を提供してくださることを願っています。

### コメント 2 by fmbenhassine (2026-12-09)

この課題を提起していただきありがとうございます、@vpavic さん！

その[スキーマ付録のセクション](https://docs.spring.io/spring-batch/reference/6.1-SNAPSHOT/schema-appendix.html#recommendationsForIndexingMetaDataTables)には、現在2つのサブセクションがあります。

- **`WHERE`句で使用されるカラム**: DAO実装の`WHERE`句で使用されるカラムをまとめた既存の表です。こちらも現在のバージョンのクエリに合わせて更新されました（[#5549](https://github.com/spring-projects/spring-batch/issues/5549)）。
- **外部キーカラム**（新規）: インデックスの候補となるメタデータテーブルの外部キーカラムを、提供されているDDLスクリプトを使用した場合にそれらのカラムへ自動的にインデックスが作成されないデータベース、およびPostgreSQL向けの例とともに記載しています。また、そのようなカラムを検出するためにご提案いただいた、PostgreSQL wikiの[Unindexed foreign keys](https://wiki.postgresql.org/wiki/Unindexed_foreign_keys)クエリへのリンクも掲載しています。
