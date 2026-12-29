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

| ビルダー | 相互排他的なメソッド | 今回の diff に含まれるか |
|---|---|---|
| `FlatFileItemReaderBuilder` | `targetType()` / `fieldSetMapper()` | 含まれる |
| `FlatFileItemWriterBuilder` | `delimited()` / `formatted()` | 含まれない |
| `JdbcBatchItemWriterBuilder` | `columnMapped()` / `beanMapped()` | 含まれない |

## 原因

`targetType()` と `fieldSetMapper()` がどちらも `FlatFileItemReaderBuilder<T>` 自身を返していたため、一方を呼んだ後でももう一方を呼べました。「どちらか一方だけ」という制約が、型に表れていなかったことになります。

制約は `build()` 時の `Assert.state` で強制されているだけでした。メンテナーもコメントで、これを「紛れもないアンチパターン」と評価しています。

## 対応方針

### 段階的なDSLの導入

PR [#4929](https://github.com/spring-projects/spring-batch/pull/4929) では、`FlatFileItemReaderBuilder` に段階的なDSL（ステップビルダー）を導入しています。メソッドの戻り値の型を途中で切り替え、次に呼べるメソッドを絞り込む手法です。

| メソッド | 変更前の戻り値 | 変更後の戻り値 |
|---|---|---|
| `targetType()` | `FlatFileItemReaderBuilder<T>` | `TargetTypeStage<T>` |
| `fieldSetMapper()` | `FlatFileItemReaderBuilder<T>` | `FieldSetMapperStage<T>` |

`TargetTypeStage` には `fieldSetMapper()` がなく、`FieldSetMapperStage` には `targetType()` がないため、続けて呼ぶとコンパイルエラーになります。

```plantuml
@startuml
state "FlatFileItemReaderBuilder" as Builder
state "TargetTypeStage" as TT
state "FieldSetMapperStage" as FSM
state "FlatFileItemReader" as Reader

[*] --> Builder
Builder --> Builder : name() / resource() / lineTokenizer() など
Builder --> TT : targetType()
Builder --> FSM : fieldSetMapper()
TT --> Reader : build()
FSM --> Reader : build()
Reader --> [*]

note bottom of TT : fieldSetMapper() は呼べない
note bottom of FSM : targetType() は呼べない
@enduml
```

各ステージの実装は、元のビルダーの同名メソッドに処理を委譲するだけです。diff 上、ファイルの読み込み処理自体に変更はありません。

### ステージに移った後に呼べるメソッド

| メソッド | `TargetTypeStage` | `FieldSetMapperStage` |
|---|---|---|
| `name()`、`resource()`、`saveState()`、`strict()`、`encoding()`、`linesToSkip()`、`skippedLinesCallback()`、`maxItemCount()`、`currentItemCount()`、`addComment()`、`recordSeparatorPolicy()`、`bufferedReaderFactory()`、`build()` | ○ | ○ |
| `prototypeBeanName()`、`beanFactory()`、`customEditors()`、`distanceLimit()`、`beanMapperStrict()` | ○ | × |
| `lineTokenizer()`、`delimited()`、`fixedLength()`、`lineMapper()` | × | × |

### アップグレード時の影響

注意したいのは、表の最後の行です。行の分割方法を決める `delimited()` などはどちらのステージにもないため、`targetType()` や `fieldSetMapper()` **より前に**呼ぶ必要があります。PR でも、既存テスト2件の呼び出し順が次のように変更されています。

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

また、`targetType()` や `fieldSetMapper()` の戻り値を `FlatFileItemReaderBuilder<T>` 型の変数で受けているコードも、型が合わなくなるため修正が必要です。

なお、コンパイル時に防げるのはメソッドチェーンでの誤用です。ビルダーを変数に保持し、別々の文で両方のメソッドを呼ぶコードは、型の上では引き続きコンパイルできます。`build()` の実行時チェックを削除する変更は diff に見当たらないため、この場合は従来どおり実行時に検出されると推測されます。

### issue の内容と diff の齟齬

| 論点 | issue 本文・コメント | diff の内容 |
|---|---|---|
| 対象範囲 | 本文は `JdbcBatchItemWriterBuilder` の調整も必要とし、メンテナーは `FlatFileItemWriterBuilder` にも同じ課題があると指摘 | `FlatFileItemReaderBuilder` のみ。残り2つはメンテナーが後続コミットでの対応を予告しているが、実施状況は入力からは確認できない |
| 非推奨期間 | コメントで、`targetType()` と `fieldSetMapper()` には非推奨期間が必要との提案あり | 非推奨化はせず、戻り値の型を直接変更 |
| 影響の広さ | 同時指定の防止にのみ言及 | 同時指定をしていないコードにも、呼び出し順の制約が生じる |
| テスト | 誤用コードがコンパイルできないことを期待 | 同時指定時の例外を確認するテストを、正しい使い方が動作することを確認するテストに置き換え。コンパイルエラーになること自体の自動検証はない |
