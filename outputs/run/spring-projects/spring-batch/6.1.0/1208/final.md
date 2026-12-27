*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 22:58:54に生成されました。*

# JdbcPagingItemReaderがテーブル修飾されたソートキーを解決できない

## 課題概要

`JdbcPagingItemReader` で複数テーブルを JOIN し、ソートキーを `M.EMPLOYEE_ID` のようにテーブル名（エイリアス）で修飾すると、読み込みに失敗することがあるバグです（[#1208](https://github.com/spring-projects/spring-batch/issues/1208)）。修飾を外すと、今度は2ページ目以降の取得で失敗する場合があります。つまり、同名のカラムを持つテーブル同士を JOIN すると、ソートキーをどちらの書き方で指定しても動かない可能性があります。

### 前提知識：ソートキーの役割

`JdbcPagingItemReader` は、`pageSize` 件ずつ SQL を発行し直してデータを読み込みます。ソートキーは次の3か所で使われます。

- `ORDER BY` 句（並び順の指定）
- 2ページ目以降の `WHERE` 条件（「前ページの最後の値より後ろ」という絞り込み）
- ページ状態の保持（読み込んだ行の `ResultSet` からキー値を取り出し、次ページの開始位置として覚えておく）

1ページ目と2ページ目以降では発行される SQL が異なるため、件数が少ないテストでは問題に気づかないことがあります。

### 報告された状況

- DB2 で `MASTER`（エイリアス `M`）と `RELEASE`（エイリアス `R`）を JOIN しており、`EMPLOYEE_ID` は両方のテーブルに存在する
- `pageSize` は200。200件未満なら正常に動作し、200件を超えると例外が発生する

| ソートキーの指定 | SQL での扱い | `ResultSet` からの値の取得 | 結果 |
|---|---|---|---|
| `EMPLOYEE_ID`（修飾なし） | どちらのテーブルのカラムか曖昧になりうる | カラム名と一致する | 2ページ目の取得で失敗（報告者の事例） |
| `M.EMPLOYEE_ID`（修飾あり） | カラムを一意に特定できる | 修飾付きの名前で検索するため、見つからないことがある | キー値の取得で失敗しうる |

### 回避策とその限界

コメントでは、`t1.table1_column1 as 't1.table1_column1'` のように、修飾名と同じ文字列を SELECT 句のカラムエイリアスに付け、それをソートキーに指定する回避策が紹介されています。ただし、次の場合は機能しないようだ、との報告もあります。

- エイリアスで実際に別のカラム名へ変更する必要がある場合（例: `t1.table1_column1 as something_else`）
- `DataclassRowMapper`（カラム名をもとに、レコードクラスなどのコンストラクター引数へ値を対応づける Spring の `RowMapper`）を使う場合

## 原因

**SQL で使う名前と、`ResultSet` から値を取り出すときの名前が区別されていなかった**ことが原因です。

修正前の `JdbcPagingItemReader` では、内部クラス `PagingRowMapper` の `mapRow()` が、ソートキーの文字列をそのまま `rs.getObject()` に渡していました。

```java
startAfterValues.put(sortKey.getKey(), rs.getObject(sortKey.getKey()));
```

`ResultSet` のカラム名は通常 `EMPLOYEE_ID` のようにテーブル修飾を含まないため、`M.EMPLOYEE_ID` ではカラムが見つからないことがあります。この挙動は JDBC ドライバーによって異なります。コメントでは、MySQL は引用符やテーブルエイリアスが付いた名前を受け付け、SQL Server と Oracle は受け付けないと報告されています。

一方、修飾なしの場合の失敗は、2ページ目の SQL に加わる `EMPLOYEE_ID > ?` が、どちらのテーブルのカラムか曖昧になるためと考えられます（issue の内容からの推測です）。

なお、添付された例外の SQL には `WHERE WHERE` というキーワードの重複があり、これが `BadSqlGrammarException` の原因ではないかという指摘もありました。この点は報告者の回答が確認できず、結論は出ていません。

## 対応方針

ソートキーを「`ResultSet` で使う名前」に変換する仕組みを追加し、修飾付きのソートキーをそのまま指定できるようにします（[PR [#450](https://github.com/spring-projects/spring-batch/issues/450)](https://github.com/spring-projects/spring-batch/pull/450)）。

### 変更内容

- `PagingQueryProvider` インターフェースに、変換後の名前を返す `getSortKeyResultName(String key)` を追加
- `AbstractSqlPagingQueryProvider` に上記メソッドの実装と、対応関係を明示的に指定する `setSortKeyResultNames(Map<String, String>)` を追加
- `JdbcPagingItemReader` の `PagingRowMapper` が、`getSortKeyResultName()` で変換した名前を使って `ResultSet` から値を取得するように変更

変わるのは `ResultSet` から値を取り出すときの名前だけです。SQL の組み立てや、保持するキー値（`startAfterValues`）のキーには、引き続き修飾付きの名前が使われます。`M.EMPLOYEE_ID` を指定すると、SQL では `M.EMPLOYEE_ID`、`ResultSet` からの取得では `EMPLOYEE_ID` が使われます。

### 名前の決まり方

`AbstractSqlPagingQueryProvider` は、次の優先順位で名前を決めます。

1. `setSortKeyResultNames()` で指定があれば、その名前
2. キーに `.` が含まれていれば、最後の `.` より後ろの部分
3. どちらでもなければ、キーをそのまま使用

| ソートキー | `setSortKeyResultNames()` の指定 | `ResultSet` で使う名前 |
|---|---|---|
| `id` | なし | `id` |
| `table.column` | なし | `column` |
| `schema.table.column` | なし | `column` |
| `foo.id` | `foo.id` → `foo_id` | `foo_id` |

### 業務への影響

修正のマイルストーンは 6.1.0 です。JOIN を使い、ソートキーを修飾している（または修飾が必要な）`JdbcPagingItemReader` があれば確認してください。

- **JOIN を使うバッチ**: `M.EMPLOYEE_ID` のような修飾付きソートキーを、カラムエイリアスの回避策なしで指定できます。ソートキーのカラムは SELECT 句に含めておく必要があります。報告者の設定例（修飾なしの `EMPLOYEE_ID`）のように両テーブルに同名カラムがある場合、バージョンを上げるだけでは直らず、ソートキーを `M.EMPLOYEE_ID` のように修飾付きへ変更する必要があると考えられます。
- **ソートキーのカラムにエイリアスを付けている場合**: `setSortKeyResultNames()` で、ソートキーとエイリアスを対応づけます（例: `queryProvider.setSortKeyResultNames(Map.of("foo.id", "foo_id"))`）。これは `AbstractSqlPagingQueryProvider` のメソッドで、今回の diff では `SqlPagingQueryProviderFactoryBean` に対応するプロパティは追加されていません。FactoryBean を使っている場合は、`HsqlPagingQueryProvider` のような DB 別の実装クラスに直接設定するなどの対応が必要です。
- **`PagingQueryProvider` を直接実装している場合**: 追加されたメソッドに default 実装がないため、`getSortKeyResultName()` の実装が必要です。`AbstractSqlPagingQueryProvider` を継承していれば、既定の実装が使われます。
- **前述の回避策を使っている場合**: 修正後は `t1.table1_column1` ではなく `table1_column1` でカラムを検索するため、カラムが見つからなくなる可能性があります（推測）。アップグレード時に動作を確認し、必要に応じて回避策をやめるか、`setSortKeyResultNames()` で元の名前を指定してください。

### issue 本文と diff の差異

- コメントで紹介されている修正は 3.0.8 向けの [PR [#453](https://github.com/spring-projects/spring-batch/issues/453)](https://github.com/spring-projects/spring-batch/pull/453) ですが、今回解析した diff は [PR [#450](https://github.com/spring-projects/spring-batch/issues/450)](https://github.com/spring-projects/spring-batch/pull/450) で、両者の関係は不明です。
- 「SELECT 句に結合先テーブルのカラムを含めるとデータを取得できない」というコメントに、直接対応する変更は diff にありません。
- 引用符付きカラム名の問題もコメントで挙がっていますが、引用符を自動で取り除く処理は diff にありません。`setSortKeyResultNames()` で引用符なしの名前を指定すれば、対応できる可能性があります。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 2.2.7、3.0.4（issue に記載された影響バージョン）
- **バグが発生したコミット**: 入力情報に記載がなく、特定できません。

報告者は、この課題が 2.1.9 で解決された（[BATCH-1848](https://jira.spring.io/browse/BATCH-1848)）ものの、それ以降のリリースには修正が見当たらないと述べています。ただし、一度直ったものが再発したのかどうかは確認できません。

修正のマイルストーンは 6.1.0 です。`for: backport-to-6.0.x` ラベルも付いていますが、6.0.x 系へ実際にバックポートされたかどうかは、入力情報からは分かりません。
