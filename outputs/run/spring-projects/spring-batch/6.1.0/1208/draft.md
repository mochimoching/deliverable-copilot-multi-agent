## 課題概要

`JdbcPagingItemReader` で複数テーブルを JOIN し、ソートキーを `M.EMPLOYEE_ID` のようにテーブル名（エイリアス）で修飾すると、読み込みに失敗することがあるバグです（[#1208](https://github.com/spring-projects/spring-batch/issues/1208)）。修飾を外すと、今度は2ページ目以降の取得で失敗する場合があります。つまり、同名のカラムを持つテーブル同士を JOIN すると、ソートキーをどちらの書き方で指定しても動かない可能性があります。

### 前提知識：ソートキーの役割

`JdbcPagingItemReader` は、`pageSize` 件ずつ SQL を発行し直してデータを読み込みます。ソートキーは次の3か所で使われます。

- `ORDER BY` 句（並び順の指定）
- 2ページ目以降の `WHERE` 条件（「前ページの最後の値より後ろ」という絞り込み）
- ページ状態の保持（読み込んだ行の `ResultSet` からキー値を取り出し、次ページの開始位置として覚えておく）

1ページ目と2ページ目以降では発行される SQL が異なるため、件数が少ないテストでは問題に気づかないことがあります。

### 報告された状況

- DB2 で `MASTER`（別名 `M`）と `RELEASE`（別名 `R`）を JOIN しており、`EMPLOYEE_ID` は両方のテーブルに存在する
- `pageSize` は200。200件未満なら正常に動作し、200件を超えると例外が発生する

| ソートキーの指定 | SQL での扱い | `ResultSet` からの値の取得 | 結果 |
|---|---|---|---|
| `EMPLOYEE_ID`（修飾なし） | どちらのテーブルのカラムか曖昧になりうる | カラム名と一致する | 2ページ目の取得で失敗（報告者の事例） |
| `M.EMPLOYEE_ID`（修飾あり） | カラムを一意に特定できる | 修飾付きの名前で検索するため、見つからないことがある | キー値の取得で失敗しうる |

### 回避策とその限界

コメントでは、`t1.table1_column1 as 't1.table1_column1'` のように、修飾名と同じ文字列を SELECT 句の列エイリアスに付け、それをソートキーに指定する回避策が紹介されています。ただし、エイリアスで実際に別のカラム名へ変更する必要がある場合や、`DataclassRowMapper` を使う場合は機能しないようだ、との報告もあります。

## 原因

**SQL で使う名前と、`ResultSet` から値を取り出すときの名前が区別されていなかった**ことが原因です。

修正前の `JdbcPagingItemReader` では、内部クラス `PagingRowMapper` の `mapRow()` が、ソートキーの文字列をそのまま `rs.getObject()` に渡していました。

```java
startAfterValues.put(sortKey.getKey(), rs.getObject(sortKey.getKey()));
```

`ResultSet` の列名は通常 `EMPLOYEE_ID` のようにテーブル修飾を含まないため、`M.EMPLOYEE_ID` では列が見つからないことがあります。この挙動は JDBC ドライバーによって異なります。コメントでは、MySQL は引用符やテーブルエイリアスが付いた名前を受け付け、SQL Server と Oracle は受け付けないと報告されています。

一方、修飾なしの場合の失敗は、2ページ目の SQL に加わる `EMPLOYEE_ID > ?` が、どちらのテーブルのカラムか曖昧になるためと考えられます（issue の内容からの推測です）。

なお、添付された例外の SQL には `WHERE WHERE` というキーワードの重複があり、これが `BadSqlGrammarException` の原因ではないかという指摘もありました。この点は報告者の回答が確認できず、結論は出ていません。

## 対応方針

ソートキーを「`ResultSet` で使う名前」に変換する仕組みを追加し、修飾付きのソートキーをそのまま指定できるようにします（[PR #450](https://github.com/spring-projects/spring-batch/pull/450)）。

### 変更内容

- `PagingQueryProvider` インターフェースに、変換後の名前を返す `getSortKeyResultName(String key)` を追加
- `AbstractSqlPagingQueryProvider` に上記メソッドの実装と、対応関係を明示的に指定する `setSortKeyResultNames(Map<String, String>)` を追加
- `JdbcPagingItemReader` の `PagingRowMapper` が、`getSortKeyResultName()` で変換した名前を使って `ResultSet` から値を取得するように変更

変わるのは `ResultSet` から値を取り出すときの名前だけです。SQL の組み立てや、保持するキー値（`startAfterValues`）のキーには、引き続き修飾付きの名前が使われます。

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

### 処理の流れ

```plantuml
@startuml
participant "JdbcPagingItemReader" as Reader
participant "PagingRowMapper" as Mapper
participant "PagingQueryProvider" as Provider
participant "ResultSet" as RS
database "DB" as DB

== 1ページ目 ==
Reader -> DB : SELECT ... ORDER BY M.EMPLOYEE_ID
DB --> Reader : 結果
loop 1行ごと
  Reader -> Mapper : mapRow()
  alt 修正前
    Mapper -> RS : getObject("M.EMPLOYEE_ID")
    RS --> Mapper : ドライバーによっては例外
  else 修正後
    Mapper -> Provider : getSortKeyResultName("M.EMPLOYEE_ID")
    Provider --> Mapper : "EMPLOYEE_ID"
    Mapper -> RS : getObject("EMPLOYEE_ID")
    RS --> Mapper : キー値
    Mapper -> Mapper : startAfterValues に\n"M.EMPLOYEE_ID" をキーとして保持
  end
end

== 2ページ目以降（修正後） ==
Reader -> DB : SELECT ... WHERE ... M.EMPLOYEE_ID > 前ページ最後の値\nORDER BY M.EMPLOYEE_ID
DB --> Reader : 次ページの結果
@enduml
```

### 業務への影響

以下は diff の内容から読み取れる影響です。

- **JOIN を使うバッチ**: `M.EMPLOYEE_ID` のような修飾付きソートキーを、列エイリアスの回避策なしで指定できます。ソートキーのカラムは SELECT 句に含めておく必要があります。
- **ソートキーのカラムに別名を付けている場合**: `setSortKeyResultNames()` で、ソートキーと別名を対応づけます。
- **`PagingQueryProvider` を直接実装している場合**: 追加されたメソッドに default 実装がないため、`getSortKeyResultName()` の実装が必要です。`AbstractSqlPagingQueryProvider` を継承していれば、既定の実装が使われます。
- **前述の回避策を使っている場合**: 修正後は `t1.table1_column1` ではなく `table1_column1` で列を検索するため、列が見つからなくなる可能性があります（推測）。アップグレード時に動作を確認し、必要に応じて回避策をやめるか、`setSortKeyResultNames()` で元の名前を指定してください。

### issue 本文と diff の差異

- コメントで紹介されている修正は 3.0.8 向けの [PR #453](https://github.com/spring-projects/spring-batch/pull/453) ですが、今回解析した diff は [PR #450](https://github.com/spring-projects/spring-batch/pull/450) です。両者の関係は入力情報からは分かりません。
- 報告者の設定例は修飾なしの `EMPLOYEE_ID` ですが、diff が直すのは修飾ありの場合です。設定例のような JOIN では、修正後にソートキーを修飾付きで指定する必要があると考えられます。
- 「SELECT 句に結合先テーブルのカラムを含めるとデータを取得できない」というコメントに、直接対応する変更は diff にありません。
- 引用符付きカラム名の問題もコメントで挙がっていますが、引用符を自動で取り除く処理は diff にありません。`setSortKeyResultNames()` で引用符なしの名前を指定すれば、対応できる可能性があります。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 2.2.7、3.0.4（issue に記載された影響バージョン）
- **バグが発生したコミット**: 入力情報に記載がなく、特定できません。

報告者は、この課題が 2.1.9 で解決された（[BATCH-1848](https://jira.spring.io/browse/BATCH-1848)）ものの、それ以降のリリースには修正が見当たらないと述べています。ただし、一度直ったものが再発したのかどうかは確認できません。

修正のマイルストーンは 6.1.0 です。`for: backport-to-6.0.x` ラベルも付いていますが、6.0.x 系へ実際にバックポートされたかどうかは、入力情報からは分かりません。
