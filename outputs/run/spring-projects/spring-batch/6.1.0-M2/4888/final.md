*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 21:54:39に生成されました。*

# 相互排他的なビルダーメソッドにコンパイル時の安全性を追加

## 課題概要

[#4888](https://github.com/spring-projects/spring-batch/issues/4888) は、`FlatFileItemReaderBuilder` の `targetType()` と `fieldSetMapper()` を同時に指定するミスを、実行時ではなく**コンパイル時**に検出できるようにする改善です。マイルストーンは 6.1.0-M2 で、`api: breaking-change` ラベルが付いた破壊的変更です。両方を指定していない既存コードでも、メソッドの呼び出し順によっては修正が必要になります（「対応方針」を参照）。

`targetType()` と `fieldSetMapper()` は、どちらもファイルの1行を分割した結果（`FieldSet`）をオブジェクトに変換する方法を決めるメソッドで、指定できるのは一方だけです。

- `targetType()`：変換先のクラスを渡し、`BeanWrapperFieldSetMapper` などに自動でマッピングさせる
- `fieldSetMapper()`：変換処理（`FieldSetMapper`）を自分で実装して渡す

ところが従来は、次のように両方を指定してもコンパイルが通り、実行時に初めて `IllegalStateException` がスローされていました。

```java
new FlatFileItemReaderBuilder<Foo>().name("fooReader")
			.resource(getResource("1;2;3"))
			.lineTokenizer(line -> new DefaultFieldSet(line.split(";")))
			.targetType(Foo.class)
			.fieldSetMapper(fieldSet -> new Foo());
```

issue では、同じ種類の問題を持つビルダーがほかにも挙げられています。

| ビルダー | 同時に指定できないメソッド | 今回の diff に含まれるか |
|---|---|---|
| `FlatFileItemReaderBuilder` | `targetType()` / `fieldSetMapper()` | 含まれる |
| `FlatFileItemWriterBuilder` | `delimited()` / `formatted()` | 含まれない |
| `JdbcBatchItemWriterBuilder` | `columnMapped()` / `beanMapped()` | 含まれない |

残り2つは、メンテナーが同じ方式で後から対応すると予告しています。この PR には含まれないため、使っている場合は移行先バージョンのリリースノートで確認してください。

## 原因

`targetType()` と `fieldSetMapper()` がどちらも `FlatFileItemReaderBuilder<T>` 自身を返していたため、一方を呼んだ後でももう一方を呼べました。「どちらか一方だけ」という制約が、型に表れていなかったことになります。

`build()` の中の `Assert.state` が、実行時にチェックしているだけでした。そのため、テストやジョブの起動でこのビルダーが実行されるまで設定ミスに気づけません。メンテナーもコメントで、これを「紛れもないアンチパターン」と評価しています。

## 対応方針

### 段階的なDSLの導入

PR [#4929](https://github.com/spring-projects/spring-batch/pull/4929) では、`FlatFileItemReaderBuilder` に段階的なDSL（ここでは、メソッドチェーンで設定を書く記法のこと）を導入しています。メソッドの戻り値の型を途中で切り替え、次に呼べるメソッドを絞り込む手法です。

| メソッド | 変更前の戻り値 | 変更後の戻り値 |
|---|---|---|
| `targetType()` | `FlatFileItemReaderBuilder<T>` | `TargetTypeStage<T>` |
| `fieldSetMapper()` | `FlatFileItemReaderBuilder<T>` | `FieldSetMapperStage<T>` |

`TargetTypeStage` には `fieldSetMapper()` がなく、`FieldSetMapperStage` には `targetType()` がないため、続けて呼ぶとコンパイルエラーになります。

各ステージの実装は、元のビルダーの同名メソッドに処理を委譲するだけです。diff 上、ファイルの読み込み処理自体に変更はありません。

### ステージに移った後に呼べるメソッド

| メソッド | `TargetTypeStage` | `FieldSetMapperStage` |
|---|---|---|
| `name()`、`resource()`、`saveState()`、`strict()`、`encoding()`、`linesToSkip()`、`skippedLinesCallback()`、`maxItemCount()`、`currentItemCount()`、`addComment()`、`recordSeparatorPolicy()`、`bufferedReaderFactory()`、`build()` | ○ | ○ |
| `prototypeBeanName()`、`beanFactory()`、`customEditors()`、`distanceLimit()`、`beanMapperStrict()` | ○ | × |
| `lineTokenizer()`、`delimited()`、`fixedLength()`、`lineMapper()` | × | × |

### アップグレード時の影響

既存コードで確認する箇所は、次の2点です。

- **(1) 呼び出し順**：`targetType()` / `fieldSetMapper()` の後で `lineTokenizer()`・`delimited()`・`fixedLength()`・`lineMapper()` を呼んでいる箇所は、これらを前に移します。上の表の最後の行のとおり、どちらのステージにもないメソッドだからです。
- **(2) 戻り値を受ける変数の型**：`targetType()` / `fieldSetMapper()` の戻り値を `FlatFileItemReaderBuilder<T>` 型の変数で受けている箇所は、`build()` まで続けて書くか、変数の型を変更後のステージ型にします。

また、`FlatFileItemReaderBuilder` のこれらのメソッドを呼ぶ共通ライブラリ（jar）がある場合は、ソースの修正が不要でも新バージョンでの再コンパイルが必要です。再コンパイルしないと、実行時に `NoSuchMethodError` になります。

(1) の例として、PR でも既存テスト2件の呼び出し順が次のように変更されています。

```java
// 変更前の順序：今回の変更後はコンパイルエラーになる
new FlatFileItemReaderBuilder<Person>().name("personReader")
	.resource(getResource("1,foo"))
	.targetType(Person.class)
	.delimited()
	.names("id", "name")
	.build();

// 変更後の順序：delimited() を targetType() より前に置く
new FlatFileItemReaderBuilder<Person>().name("personReader")
	.resource(getResource("1,foo"))
	.delimited()
	.names("id", "name")
	.targetType(Person.class)
	.build();
```

なお、コンパイル時に防げるのはメソッドチェーンでの誤用です。ビルダーを変数に保持し、別々の文で両方のメソッドを呼ぶコードは、型の上では引き続きコンパイルできます。`build()` の実行時チェックを削除する変更は diff に見当たらないため、この場合は従来どおり実行時に検出されると推測されます。

```java
var builder = new FlatFileItemReaderBuilder<Foo>();
builder.targetType(Foo.class);
builder.fieldSetMapper(fieldSet -> new Foo()); // コンパイルは通る
```

### issue の内容と diff の齟齬

| 論点 | issue 本文・コメント | diff の内容 |
|---|---|---|
| 非推奨期間 | コメントで、`targetType()` と `fieldSetMapper()` には非推奨期間が必要との提案あり | 非推奨化はせず、戻り値の型を直接変更 |
| テスト | 誤用コードがコンパイルできないことを期待 | 同時指定時の例外を確認するテストを、正しい使い方が動作することを確認するテストに置き換え。コンパイルエラーになること自体の自動検証はない |
