# JdbcPagingItemReaderがテーブル修飾されたソートキーを解決できない

**Issue番号**: #1208
**状態**: closed | **作成者**: spring-projects-issues | **作成日**: 2015-06-10
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0
**URL**: https://github.com/spring-projects/spring-batch/issues/1208

## 内容

**[Niraj Gadgilwar](https://jira.spring.io/secure/ViewProfile.jspa?name=gadginir)** が **[BATCH-2394](https://jira.spring.io/browse/BATCH-2394?redirect=false)** を起票し、コメントしました

私のプロジェクトでは Spring Batch の 3.0.4.RELEASE バージョンを使用しています。DB2 からレコードを読み込むために `JdbcPagingItemReader` を使用しているバッチがあります。その中で 2 つのテーブルを JOIN し、いくつかの where 条件を指定しています。最後に、レコードをソートしたいカラムを指定しています。しかし、テーブルエイリアスを使用しているため、エラーが発生します。エイリアス名を省略すると、今度は次の結果セットを取得する際に問題が発生します。調べたところ、この課題は [2.1.9 Release] (https://jira.spring.io/browse/BATCH-1848) で解決されたことがわかりましたが、それ以降のリリースではその修正を見つけられませんでした。この課題について、また解決策について、何かご存じの方はいらっしゃいますか。

クエリ設定のコードスニペットは以下のとおりです。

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

また、`JdbcPagingItemReader` の設定には以下の値が含まれています。

\<property name="pageSize" value="200" />
\<property name="fetchSize" value="20" />
レコードが 200 件未満の場合、クエリは完全に動作します。レコードが 200 件を超える場合、以下に添付した例外が発生します。


---

**影響を受けるバージョン:** 2.2.7, 3.0.4

**参照 URL:** http://stackoverflow.com/questions/30260179/spring-batch-join-query-in-sqlpagingqueryproviderfactorybean-not-working?noredirect=1#comment48654382_30260179

**添付ファイル:**
- [Exception.txt](https://jira.spring.io/secure/attachment/22901/Exception.txt) (_6.98 kB_)

投票 1 件、ウォッチャー 9 人


## コメント

### コメント 1 by spring-projects-issues (2015-06-18)

**[Basavaraj](https://jira.spring.io/secure/ViewProfile.jspa?name=basavarajdhanashetti)** がコメントしました

こんにちは。

私も同じ問題に遭遇しました。もう 1 点指摘しておきたいのは、`selectClause` プロパティに結合先テーブルのカラムが含まれている場合、`SqlPagingQueryProviderFactoryBean` がデータを取得しないということです。

例:
\<property name="selectClause" value="SELECT M.*, R.XYZ, R.ABC " />

よろしくお願いします。
Basavaraj Dhanashetti


### コメント 2 by spring-projects-issues (2016-04-08)

**[hari iyer](https://jira.spring.io/secure/ViewProfile.jspa?name=iyerha)** がコメントしました

こんにちは。
私の問題は、ソートカラム名が引用符で囲まれていることです（悪い設計ですが、そのまま使わざるを得ません）。MySQL の jdbc ドライバーは、`ResultSet` から値を取得する際に引用符付きのカラム名（およびテーブルエイリアス）を問題なく受け付けますが、SQL Server と Oracle は受け付けません。値を取得する呼び出しの前に、ソートキー名から識別子の引用符を取り除くことができればよいのですが。
ソートキーは 3 つの目的、すなわち order by 句、where 句、およびページ状態の保持に使用されます。`getSortKeysWithoutAliases()` によって order by 句をカスタマイズすることはできますが、ページ状態の値を取得するためのキー名をカスタマイズする手段はありません。`PagingRowMapper` がキーの値を取得するために使用する新しいメソッドを、`JdbcPagingItemReader` に追加するのはどうでしょうか。
よろしくお願いします。
Hari.


### コメント 3 by spring-projects-issues (2016-04-20)

**[Michael Minella](https://jira.spring.io/secure/ViewProfile.jspa?name=mminella)** がコメントしました

添付された例外では、SQL 文で `EMPLOYEE_ID` がどのテーブルのものかが指定されておらず、設定にもエイリアスが付いていません。以下を使用してみましたか。

```xml
<property name="sortKey" value="M.EMPLOYEE_ID" />
```



### コメント 4 by spring-projects-issues (2016-04-25)

**[Niraj Gadgilwar](https://jira.spring.io/secure/ViewProfile.jspa?name=gadginir)** がコメントしました

はい。エイリアスを使用する方法も試しましたが、失敗しました。`EMPLOYEE_ID` カラムは両方のテーブルに存在します。
実際のクエリは、ここに投稿したものとは少し異なっていました。しかし、そちらにも JOIN がありました。ここでは簡単な例を挙げましたが、スタックトレースは（クエリに一部変更を加えたうえで）そのままコピーしました。クエリに問題はありません。なぜなら、前述のとおり、最初の `pageSize` 件のレコードでは動作し、次の `pageSize` 分のセットを取得しようとすると失敗するからです。


### コメント 5 by spring-projects-issues (2017-02-18)

**[Siddharth Sharma](https://jira.spring.io/secure/ViewProfile.jspa?name=ssharma)** がコメントしました

3.0.8 向けの修正 : https://github.com/spring-projects/spring-batch/pull/453


### コメント 6 by spring-projects-issues (2017-03-02)

**[Bridger Howell](https://jira.spring.io/secure/ViewProfile.jspa?name=bhowell)** がコメントしました

[BATCH-2478](https://jira.spring.io/browse/BATCH-2478) と [BATCH-2467](https://jira.spring.io/browse/BATCH-2467) は、この課題とほぼ重複しているように見えます。


### コメント 7 by spring-projects-issues (2019-01-09)

**[Mahmoud Ben Hassine](https://jira.spring.io/secure/ViewProfile.jspa?name=mbenhassine)** がコメントしました

@ [Niraj Gadgilwar](https://jira.spring.io/secure/ViewProfile.jspa?name=gadginir)

添付ファイルのクエリには、`WHERE` キーワードが 2 つ含まれています。

```sql
SELECT M.* FROM MASTER AS M JOIN RELEASE AS R ON M.EMPLOYEE_ID = R.EMPLOYEE_ID WHERE WHERE R.COLUMN_1 = ? 

						AND ((EMPLOYEE_ID > ?)) ORDER BY EMPLOYEE_ID ASC FETCH FIRST 200 ROWS ONLY

```

これが `BadSqlGrammarException` の原因ではないでしょうか。以下のスニペットから "WHERE" を削除した後も課題が発生するかどうか、確認していただけますか。

```xml
<property name="whereClause" >

<value>

<![CDATA[

WHERE R.COLUMN_1 = ? 

]]>

```

これに関するもう 1 つの重要な注意点です。

> クエリに問題はありません。なぜなら、前述のとおり、最初の `pageSize` 件のレコードでは動作し、次の `pageSize` 分のセットを取得しようとすると失敗するからです。

最初のレコードセットを取得するクエリと、後続のセットを取得するクエリは異なります。そのため、クエリに問題がないように見えるかもしれませんが、それは最初のセットについてのみ当てはまります。


### コメント 8 by joseph-freeman (2020-06-30)

この課題の状況はどうなっていますか。

### コメント 9 by fmbenhassine (2020-07-06)

この課題のステータスは "waiting for reporter"（報告者待ち）です（以前のコメントで説明したとおりです）。

### コメント 10 by deepak-kongath (2021-06-22)

私も同様の課題に直面しました。私の解決方法は、カラム名をエイリアスとして指定し、同じものをソートキーで使用することでした。
例: テーブル person には name、person_id、dob があります
テーブル address には address_id、person_id、place name があります

クエリは select a.person_id as "a.person_id" from Person a inner join Address b on a.person_id=b.person_id となります

そして、ソートキーには "a.person_id" を指定しました

### コメント 11 by himadripant (2021-12-15)

@deepak-kongath さん、どうもありがとうございます。この方法でうまくいきました。

1. select 句で、カラム名と同じカラム名エイリアスを使用する - `t1.table1_column1 as 't1.table1_column1'`
2. select 句で、カラム名エイリアスをシングルクォート (`'`) で囲む - `t1.table1_column1 as 't1.table1_column1'`
3. カラム名エイリアスをソートキーとして使用する - `setSortKey("t1.table1_column1")`

`kotlin` で私が行った内容は以下のとおりです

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

以下のいずれかに該当する場合、この回避策は機能しないようです

a) エイリアスで実際にカラム名を変更する必要がある場合。例: `t1.table1_column1 as something_else`
b) `DataclassRowMapper` を使用している場合
