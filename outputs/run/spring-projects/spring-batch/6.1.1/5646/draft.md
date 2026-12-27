## 課題概要

`?` プレースホルダーと PostgreSQL の `::` キャストを併用した SQL が、正しい SQL であるにもかかわらず `JdbcBatchItemWriter` や `JdbcPagingItemReader` で拒否されるバグです（[#5646](https://github.com/spring-projects/spring-batch/issues/5646)）。

たとえば、次のように `jsonb` 型のカラムへ書き込む設定が該当します。

```java
new JdbcBatchItemWriterBuilder<Record>()
	.dataSource(dataSource)
	.sql("INSERT INTO records (id, payload) VALUES (?, ?::jsonb)")
	.itemPreparedStatementSetter((item, ps) -> {
		ps.setLong(1, item.id());
		ps.setString(2, item.payload());
	})
	.build();
```

この SQL には名前付きパラメータが含まれていませんが、「混在している」と判定されて次の例外になります。

```
InvalidDataAccessApiUsageException: You can't use both named parameters and classic "?" placeholders: INSERT INTO records (id, payload) VALUES (?, ?::jsonb)
```

書き込みだけでなく、where 句に `created::date = ?` のような条件を指定したページングリーダーでも同じことが起こります。PostgreSQL を使うバッチで、JSON データの登録や、日時カラムを日付に変換した絞り込みをしている場合に影響を受けます。

**用語の補足**

- **`::`**: PostgreSQL の型変換（キャスト）の記法です。`?::jsonb` は「バインドした値を `jsonb` 型に変換する」という意味になります。
- **`?` と `:name`**: 前者は位置で、後者は名前で値を割り当てるプレースホルダーです。例外メッセージのとおり、1つの SQL に両方を混在させることはできません。
- **`JdbcParameterUtils`**: SQL 文字列を走査し、プレースホルダーを数えるユーティリティクラスです。今回のバグはこのクラスにあります。

## 原因

`JdbcParameterUtils` の `countParameterPlaceholders` メソッドが、`::` キャストを名前付きパラメータとして数えていたことが原因です。

このメソッドは SQL を1文字ずつ調べます。修正前は、引用符の外で `:` または `&` を見つけると、一律に名前付きパラメータの開始候補として扱っていました。`::` を区別する判定がなかったため、`?::jsonb` は `?` と `:jsonb` の2種類のパラメータとして数えられ、混在とみなされていました。

## 対応方針

[PR #5647](https://github.com/spring-projects/spring-batch/pull/5647) で、`JdbcParameterUtils` の `countParameterPlaceholders` に `::` を読み飛ばす分岐が追加されました。

```java
if (sql.startsWith("::", i)) {
	// PostgreSQL-style "::" casting operator, not a named parameter
	i++;
}
else if (sql.charAt(i) == ':' || sql.charAt(i) == '&') {
	// 従来どおり、名前付きパラメータとして処理
```

ポイントは、`::` の判定を `:` / `&` の判定より**前**に置いたことです。`::` は2文字まとめて読み飛ばされ、単独の `:name` や `&name` はこれまでどおり名前付きパラメータとして扱われます。

修正後の判定の流れは次のとおりです（引用符の処理は簡略化しています）。

```plantuml
@startuml
title countParameterPlaceholders の判定の流れ（修正後）
start
while (未処理の文字がある?) is (はい)
  if (引用符の中?) then (はい)
    :パラメータとして数えない;
  else (いいえ)
    if ("::" で始まる?) then (はい)
      #LightGreen:【追加】"::" の2文字を読み飛ばす;
    else (いいえ)
      if (":" または "&"?) then (はい)
        :名前付きパラメータとして処理;
      else (いいえ)
        if ("?" である?) then (はい)
          :"?" の数を加算;
        else (いいえ)
          :何もしない;
        endif
      endif
    endif
  endif
  :次の文字へ進む;
endwhile (いいえ)
stop
@enduml
```

修正前後の違いは次のとおりです。

| SQL の例 | `?` の数 | 修正前の名前付きパラメータ | 修正後の名前付きパラメータ | 修正による変化 |
|---|---|---|---|---|
| `VALUES (?, ?::jsonb)` | 2 | `:jsonb` を誤検出 | なし | 拒否 → 使用可能 |
| `WHERE created::date = ?` | 1 | `:date` を誤検出 | なし | 拒否 → 使用可能 |

追加されたテスト `testCountParameterPlaceholdersWithTypeCast` では、この2パターンの SQL について、`?` の数がそれぞれ2と1になり、名前付きパラメータの一覧が空のままであることを確認しています。

**利用者への影響**

修正を含むバージョンでは、該当する SQL を書き換えずにそのまま使えます。マイルストーンは 6.1.1 です。`for: backport-to-6.0.x` ラベルも付いており 6.0.x 系へのバックポート対象ですが、どのバージョンに含まれるかは入力情報からは分かりません。

**issue 本文と diff の整合性**

issue で指摘された箇所と diff の修正箇所は一致しており、齟齬は見当たりません。`::` を名前付きパラメータとして扱わないという期待動作（issue では Spring Framework の `NamedParameterUtils` が同様の例として挙げられています）にも沿っています。なお、追加されたテストは `JdbcParameterUtils` 単体のもので、`JdbcBatchItemWriter` や `JdbcPagingItemReader`、実際の PostgreSQL を通したテストは diff に含まれていません。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 6.0.x および main ブランチ（issue で報告された環境）。最初に発生したバージョンや、5.x 以前への影響は入力情報からは特定できません。
- **バグが発生したコミット**: 入力情報に記載がなく、特定できないためリンクは掲載していません。修正側の変更は [PR #5647](https://github.com/spring-projects/spring-batch/pull/5647) を参照してください。
