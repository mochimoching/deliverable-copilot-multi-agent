*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 21:52:35に生成されました）*

# 相互排他的なビルダーメソッドにコンパイル時の安全性を追加

**Issue番号**: #4888
**状態**: closed | **作成者**: patbaumgartner | **作成日**: 2025-06-13
**ラベル**: in: infrastructure, type: feature, type: enhancement, api: breaking-change
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/4888

## 内容

`targetType()`と`fieldSetMapper()`を同時に使用できないようにするため、`FlatFileItemReaderBuilder`にカスタムDSL（ビルダー）を用意します。これにより、この破壊的変更に対してコンパイル時のフィードバックが得られるはずです。

より一貫性を持たせるために、`JdbcBatchItemWriterBuilder`も調整する必要があります。これは`collumnMapped()`と`beanMapped()`に影響します。

**期待される動作**

次のコードスニペットはコンパイルできないようにすべきです。

```java
new FlatFileItemReaderBuilder<Foo>().name("fooReader")
			.resource(getResource("1;2;3"))
			.lineTokenizer(line -> new DefaultFieldSet(line.split(";")))
			.targetType(Foo.class)
			.fieldSetMapper(fieldSet -> new Foo());
```

**現在の動作**

現在は、実行時に`IllegalStateException`がスローされます。

## コメント

### コメント 1 by HyunsangHan (2025-06-15)

とても良い指摘だと思います。

`FlatFileItemReaderBuilder`の課題について、考えられる方向性に関するご意見を伺いたいです。

現在、`targetType()`と`fieldSetMapper()`は同じビルダーインスタンスに対して両方とも呼び出すことができ、実行時エラーにつながる可能性があります。これを防ぐために、次のようなステップビルダーパターンの使用を検討しています。

- `targetType()`を呼び出した後は、`fieldSetMapper()`にアクセスできなくなります（逆も同様です）。
- これは、ビルダーの異なる状態を表す個別のインターフェースを定義することで実現します。
- `FlatFileItemReaderBuilder`の`targetType()`と`fieldSetMapper()`には、非推奨期間が必要になります。

この方向性は妥当でしょうか？

### コメント 2 by snowykte0426 (2025-07-24)

こんにちは！この課題に対処するため、PR [#4929](https://github.com/spring-projects/spring-batch/issues/4929) を作成しました。`targetType()`と`fieldSetMapper()`の同時使用を防ぐ、ステージベースのDSLパターンを使用しています。

### コメント 3 by fmbenhassine (2026-09-17)

これは妥当な課題です。提起していただきありがとうございます！

`targetType()`/`fieldSetMapper()`（および、ご指摘のとおり、同様に`JdbcBatchItemWriterBuilder`の`columnMapped()`/`beanMapped()`）は相互排他的ですが、`build()`時に`Assert.state`によって強制されているだけであり、これは紛れもないアンチパターンです。同じ課題は`FlatFileItemWriterBuilder`（`delimited()`/`formatted()`）にも存在します。

PR [#4929](https://github.com/spring-projects/spring-batch/issues/4929) は、コンパイル時の安全性のために段階的なDSLを使用して`FlatFileItemReaderBuilder`を修正します。私の方で、同じアプローチを`FlatFileItemWriterBuilder`と`JdbcBatchItemWriterBuilder`に適用するコミットを続けて行います。
