# Improve recommendations for indexing metadata tables

**Issue番号**: #4551
**状態**: closed | **作成者**: vpavic | **作成日**: 2024-02-15
**ラベル**: in: documentation, type: enhancement
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/4551

## 内容

[_Recommendations for Indexing Metadata Tables_](https://docs.spring.io/spring-batch/reference/schema-appendix.html#recommendationsForIndexingMetaDataTables) section of the reference manual provides some guidance for indexing Spring Batch tables. However, this is focused solely on where clauses in SQL statements while it should arguably also consider foreign keys as indexing those plays important role in speeding up queries involving joins.

On PostgreSQL, detecting such columns can be done using [something like this](https://wiki.postgresql.org/wiki/Unindexed_foreign_keys).

## コメント

### コメント 1 by wondywang (2025-01-16)

I hope someone can provide the best solution for MySQL or Oracle.

### コメント 2 by fmbenhassine (2026-12-09)

Thank you for raising this, @vpavic!

That [section of the schema appendix](https://docs.spring.io/spring-batch/reference/6.1-SNAPSHOT/schema-appendix.html#recommendationsForIndexingMetaDataTables) now has two subsections:

- **Columns Used in `WHERE` Clauses**: the existing table of the columns used in the `WHERE` clauses of the DAO implementations, which was also updated to match the queries of the current version (#5549).
- **Foreign Key Columns** (new): the foreign key columns of the metadata tables that are candidates for an index, with the databases on which they are not indexed automatically when using the provided DDL scripts, and an example for PostgreSQL. It also links to the [Unindexed foreign keys](https://wiki.postgresql.org/wiki/Unindexed_foreign_keys) query of the PostgreSQL wiki that you suggested to detect such columns.
