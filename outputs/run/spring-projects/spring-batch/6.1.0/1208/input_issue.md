# JdbcPagingItemReader fails to resolve table-qualified sort keys

**Issue番号**: #1208
**状態**: closed | **作成者**: spring-projects-issues | **作成日**: 2015-06-10
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0
**URL**: https://github.com/spring-projects/spring-batch/issues/1208

## 内容

**[Niraj Gadgilwar](https://jira.spring.io/secure/ViewProfile.jspa?name=gadginir)** opened **[BATCH-2394](https://jira.spring.io/browse/BATCH-2394?redirect=false)** and commented

I am using 3.0.4.RELEASE version of Spring Batch in my project. I have a batch which is using JdbcPagingItemReader to read records from DB2. In that I have a JOIN on 2 tables and have some where conditions. At the last I am providing column by which I want to sort my records. But because I am using table aliases, its giving me error. When skipping alias name, then its give problem while fetching the next set of result. I searched and found that this issue got resolved in [2.1.9 Release] (https://jira.spring.io/browse/BATCH-1848) but I couldn't find the fix in later releases. Anybody has any idea about this issue and the solution too.

You can find the code snippet of query configuration below.

\<bean id="releaseSqlPagingQueryProvider" class="org.springframework.batch.item.database.support.SqlPagingQueryProviderFactoryBean">
\<property name="dataSource" ref="dataSource" />
\<property name="selectClause" value="SELECT M.* " />
\<property name="fromClause" value="FROM MASTER AS M JOIN RELEASE AS R ON M.EMPLOYEE_ID = R.EMPLOYEE_ID " />
\<property name="whereClause" >
\<value>
\<![CDATA[
WHERE R.COLUMN_1 = ? 
]]>
\</value>
\</property>                 
\<property name="sortKey" value="EMPLOYEE_ID" />

And the configuration for JdbcPagingItemReader contains below values.

\<property name="pageSize" value="200" />
\<property name="fetchSize" value="20" />
When there are less than 200 records, query works perfectly. When there are more than 200 records, I get below attached exception.


---

**Affects:** 2.2.7, 3.0.4

**Reference URL:** http://stackoverflow.com/questions/30260179/spring-batch-join-query-in-sqlpagingqueryproviderfactorybean-not-working?noredirect=1#comment48654382_30260179

**Attachments:**
- [Exception.txt](https://jira.spring.io/secure/attachment/22901/Exception.txt) (_6.98 kB_)

1 votes, 9 watchers


## コメント

### コメント 1 by spring-projects-issues (2015-06-18)

**[Basavaraj](https://jira.spring.io/secure/ViewProfile.jspa?name=basavarajdhanashetti)** commented

HI,

I also came across same problem. One more to point out is SqlPagingQueryProviderFactoryBean doesn't fetch data when selectClause property has any joined table columns.

example:
\<property name="selectClause" value="SELECT M.*, R.XYZ, R.ABC " />

Thanks,
Basavaraj Dhanashetti


### コメント 2 by spring-projects-issues (2016-04-08)

**[hari iyer](https://jira.spring.io/secure/ViewProfile.jspa?name=iyerha)** commented

Hi,
My problem is that my sort column name is quoted (bad design, but I am stuck with it). While MySQL jdbc driver is happy with quoted column names (and table aliases) when retrieving the value from the ResultSet, SQL Server and Oracle are not. I wish I could strip out the identifier quotes from the sort key name before the call to get the value.
The sort key is used for 3 purposes viz. the order by clause, the where clause, and to keep page state. While getSortKeysWithoutAliases() allows for customizing the order by clause, there is none for customizing the key name to retrieve the page state value. Perhaps a new method in the JdbcPagingItemReader to be used by the PagingRowMapper to get the key value?
Thanks,
Hari.


### コメント 3 by spring-projects-issues (2016-04-20)

**[Michael Minella](https://jira.spring.io/secure/ViewProfile.jspa?name=mminella)** commented

In the attached exception, the SQL statement doesn't specify which table `EMPLOYEE_ID` is coming from and your configuration doesn't have an alias on it.  Have you tried using the following?

```xml
<property name="sortKey" value="M.EMPLOYEE_ID" />
```



### コメント 4 by spring-projects-issues (2016-04-25)

**[Niraj Gadgilwar](https://jira.spring.io/secure/ViewProfile.jspa?name=gadginir)** commented

Yes. I have tried it using alias too. But it got failed. EMPLOYEE_ID column is present in both table.
My actual query was a bit different than what I posted here. But it too had a JOIN. Here I have mentioned a simple example but copied the stack trace(with some modification in its query) as it is. There is nothing wrong with the query because it works for first pageSize number of records and fails when try to fetch the next set of pageSize as mentioned.


### コメント 5 by spring-projects-issues (2017-02-18)

**[Siddharth Sharma](https://jira.spring.io/secure/ViewProfile.jspa?name=ssharma)** commented

Fix for 3.0.8 : https://github.com/spring-projects/spring-batch/pull/453


### コメント 6 by spring-projects-issues (2017-03-02)

**[Bridger Howell](https://jira.spring.io/secure/ViewProfile.jspa?name=bhowell)** commented

Looks to me like [BATCH-2478](https://jira.spring.io/browse/BATCH-2478) and [BATCH-2467](https://jira.spring.io/browse/BATCH-2467) are near duplicates of this issue.


### コメント 7 by spring-projects-issues (2019-01-09)

**[Mahmoud Ben Hassine](https://jira.spring.io/secure/ViewProfile.jspa?name=mbenhassine)** commented

@ [Niraj Gadgilwar](https://jira.spring.io/secure/ViewProfile.jspa?name=gadginir)

The query in the attached file contains two `WHERE` keywords:

```sql
SELECT M.* FROM MASTER AS M JOIN RELEASE AS R ON M.EMPLOYEE_ID = R.EMPLOYEE_ID WHERE WHERE R.COLUMN_1 = ? 
						AND ((EMPLOYEE_ID > ?)) ORDER BY EMPLOYEE_ID ASC FETCH FIRST 200 ROWS ONLY
```

Isn't that the cause of the `BadSqlGrammarException`? Can you please confirm the issue is still happening after removing "WHERE" from the following snippet?

```xml
<property name="whereClause" >
<value>
<![CDATA[
WHERE R.COLUMN_1 = ? 
]]>
```

Another important note about this:

> There is nothing wrong with the query because it works for first pageSize number of records and fails when try to fetch the next set of pageSize as mentioned.

The query that fetches the first set of records and the query that fetches subsequent sets are different, so it might look like there is nothing wrong with the query but this is only true for the first set.


### コメント 8 by joseph-freeman (2020-06-30)

What's the status on this issue?

### コメント 9 by fmbenhassine (2020-07-06)

The status of this issue is "waiting for reporter" (as explained in my previous comment).

### コメント 10 by deepak-kongath (2021-06-22)

I had faced the similar issue and how i solved was to put column name as alias and use the same in the sort key.
eg: table person has name , person_id and dob
table address has address_id, person_id, place name

the query will be select a.person_id as "a.person_id" from Person a inner join Address b on a.person_id=b.person_id

and in the sort key , i provided "a.person_id"

### コメント 11 by himadripant (2021-12-15)

Much thanks @deepak-kongath, this did work for me. 

1. Using the same column name alias as that in column name in the select clause - `t1.table1_column1 as 't1.table1_column1'`
2. Enclosing the column name alias in single quote (`'`) in the select clause - `t1.table1_column1 as 't1.table1_column1'`
3. Used the column name alias as the sort key - `setSortKey("t1.table1_column1")`

Here's what I did in `kotlin`

```kotlin
    @Bean
    @StepScope
    fun readQueryProvider() = SqlPagingQueryProviderFactoryBean().apply {
        setDataSource(dataSource)
        setSelectClause("select t1.table1_column1 as 't1.table1_column1', t1.table1_column2,"
                + " t1.table1_column3, t2.table2_column2, t3.table3_column3")
        setFromClause("table1 t1"
                + " inner join table2 t2 on t1.table1_column1 = t2.table2_column1"
                + " inner join table3 t3 on t2.table2_column2 = t3.table3_column2"
                + " inner join table4 t4 on t1.table1_column1 = t4.table4_column1")
        setWhereClause("where t3.table3_column2 = :placeholder1" 
				+ " and t2.table2_column3 = :placeholder2 and t4.table4_column2 = :placeholder3")
        setSortKey("t1.table1_column1")
    }
```

 

### コメント 12 by madorb (2022-03-28)

This workaround doesn't seem to work if you're doing either of the below

a) You have to actually change the column name in the alias i.e. `t1.table1_column1 as something_else`
b) You are using the `DataclassRowMapper`
