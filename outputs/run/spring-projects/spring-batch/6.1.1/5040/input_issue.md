# Add appendix with database related caveats and performance tips and tricks

**Issue番号**: #5040
**状態**: closed | **作成者**: fmbenhassine | **作成日**: 2025-10-20
**ラベル**: in: documentation, type: enhancement, related-to: item-readers-writers
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5040

## 内容


### Discussed in https://github.com/spring-projects/spring-batch/discussions/5032

<div type='discussions-op-text'>

<sup>Originally posted by **Sax388** October 17, 2025</sup>
Hi there,

I spent a little (too much) time figuring out why my batch job was running into out-of-memory (OOM) errors until finally figuring out that with `postgresql` you have to disable `auto-commit` in your datasource (**to prevent materializing the full result set in memory**). In my case `hikariDataSource.setAutoCommit(false)` did the trick:

```java
@Bean
@ConfigurationProperties("spring.datasource.revenue-message.configuration")
public HikariDataSource revenueMessagesDataSource(
  @Qualifier("revenueMessagesDataSourceProperties")
      DataSourceProperties revenueMessagesDataSourceProperties) {
  var hikariDataSource = revenueMessagesDataSourceProperties
          .initializeDataSourceBuilder()
          .type(HikariDataSource.class)
          .build();

  // To make use of JdbcCursorItemReader from Spring Batch, see https://jdbc.postgresql.org/documentation/query/#getting-results-based-on-a-cursor
  hikariDataSource.setAutoCommit(false);

  return hikariDataSource;
}
```

I looked at the docs here https://docs.spring.io/spring-batch/reference/readers-and-writers/database.html and I would have loved a small admonition box in which this oddity was mentioned <3.

Thanks in advance 🙂 </div>

## コメント

### コメント 1 by fmbenhassine (2025-10-20)

I agree and I can relate, because I also spent as much time and energy (and lost some hair during debugging sessions) before discovering that MySQL only streams data when the fetch size is set to `Integer.MIN_VALUE`.. see "ResultSet" section here: https://dev.mysql.com/doc/connector-j/en/connector-j-reference-implementation-notes.html.

Another similar caveat with PostgreSQL as well is when the item writer get stuck when trying to update rows selected by the reader using `SELECT ... FOR UPDATE SKIP LOCKED`, see https://stackoverflow.com/questions/77358701/how-to-enable-itemwriter-to-write-items-to-database-when-rows-are-locked-by-item/77373190#77373190.

Even though these are DB specific issues, it would be great if Spring Batch warns about them in the docs.

### コメント 2 by benelog (2025-11-28)



As partially noted above, to prevent loading the entire ResultSet into memory when using MySQL, there are two primary approaches available.

1.  **Streaming results one row at a time**
    * Call `JdbcCursorItemReader.setFetchSize(Integer.MIN_VALUE)`.
    *  `JdbcCursorItemReader.setVerifyCursorPosition(false)` must also be called.
2. **Cursor-based**
    * Add `useCursorFetch=true` to the JDBC URL properties.
    * Call `JdbcCursorItemReader.setFetchSize(int)` with a specific fetch size.

Additionally, if the documentation aims to include DBMS-specific tips, it would be beneficial to mention that adding `rewriteBatchedStatements=true` to the JDBC URL significantly improves performance when using `JdbcBatchItemWriter` with MySQL.  If other developers also agree that this documentation is needed in Spring Batch, I can open a separate issue dedicated to `JdbcBatchItemWriter`.

For reference, I have documented more detailed information helpful for optimization when using Spring Batch with MySQL at the following URL:  https://gist.github.com/benelog/e7560ccf29c4365d939e9c3d210f9086


### コメント 3 by fmbenhassine (2025-12-04)

@benelog That's a great write up! Thank you for sharing it🙏

I think it would be a good idea to summarise all these performance tips and tricks (general ones and DB specific ones) in an appendix as part of the reference documentation.

### コメント 4 by benelog (2026-10-02)

The write-up linked in my comment above has moved to https://tech.benelog.net/mysql-jdbc-batch-options and will be maintained there.

### コメント 5 by fmbenhassine (2026-12-09)

Resolved with #5420, #5096 and related refinement commits. Thanks to @helloJosh and @won-seoop for the PRs.

@benelog Thanks again for sharing your write up. I took some parts of it in the appendix, and gave you credit in aa6fbcd388dd43c5b6074ca2206e821747871b62.
