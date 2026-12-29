*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 22:03:20に生成されました。*

# JPAアイテムリーダー/ライターのsetEntityManagerFactoryを非推奨化

## 課題概要

JPA用のアイテムリーダー `JpaPagingItemReader` とアイテムライター `JpaItemWriter` から、`setEntityManagerFactory` をなくそうという改善提案です（[#5101](https://github.com/spring-projects/spring-batch/issues/5101)、マイルストーン 6.1.0-M2）。diffのとおりなら、`setEntityManagerFactory` を呼んでいるコードはコンパイルエラーになり、コンストラクタで渡す形への書き換えが必要です。

**`EntityManagerFactory` とは**: JPAの `EntityManager` を生成するファクトリーです。どのデータベースにどの設定で接続するかは、このファクトリーの構成で決まります。

両クラスは、6.0で追加されたコンストラクタで `EntityManagerFactory` を必須で受け取るのに、setterも残っていて後から差し替えられる状態でした。

issueでは、次のように主張しています。

- コンストラクタが `null` でないファクトリーを受け取る前提なので、`entityManagerFactory` フィールドを `final` にし、対応するsetterを削除すべきである
- リーダー/ライターは、処理中に `entityManagerFactory` を変更すべきではない
- 別のファクトリーを使う必要があるなら、新しいリーダー/ライターを定義すべきである

## 原因

不具合ではなく、APIの設計に一貫性がなかったことが変更の背景です。

- コンストラクタで `EntityManagerFactory` を必須にしているのに、フィールドが `final` ではなく、公開setterの `setEntityManagerFactory` も残っていた
- コンストラクタは `Assert.notNull` で `null` でないことを検証するが、setterには `null` チェックがなく、`null` でないという前提を後から崩せた

なお、このsetterによって実際に障害が起きたという報告は、issueには記載されていません。

## 対応方針

### 変更内容

[PR [#5102](https://github.com/spring-projects/spring-batch/issues/5102)](https://github.com/spring-projects/spring-batch/pull/5102) のdiffでは、`JpaItemWriter` と `JpaPagingItemReader` の両方で、`entityManagerFactory` フィールドを `final` にし、setterを削除しています。これにより、ファクトリーを渡す方法はコンストラクタに一本化され、生成後は常に同じファクトリーを使うようになります。

### setterは非推奨化か、削除か

「非推奨化」なのか「削除」なのかが、情報源によって異なります。

| 情報源 | setterの扱い |
|---|---|
| issueのタイトル・ラベル（`api: deprecation`） | 非推奨化 |
| issueの本文 | 削除 |
| PRのdiff | 削除（`@Deprecated` の付与はなし） |

最終的なリリースでsetterが削除されたのか、非推奨として残されたのかは、issueとPRのdiffだけでは判断できません。アップグレード時には、使用するバージョンのAPIドキュメントやリリースノートを確認してください。

### 利用者への影響と対応

diffのとおりに取り込まれた場合、この2クラスの `setEntityManagerFactory` を直接呼んでいるコードはコンパイルエラーになります。非推奨化にとどまる場合でも、早めに次の対応をしておくと安全です。

コンストラクタで渡しているだけのコードや、ビルダー（`JpaPagingItemReaderBuilder`、`JpaItemWriterBuilder`）の `entityManagerFactory(...)` で指定しているコードは、このsetterを呼んでいないため修正不要です。

1. `JpaPagingItemReader` と `JpaItemWriter` に対する `setEntityManagerFactory` の呼び出しを、プロジェクト内で検索する
2. 該当箇所を、コンストラクタで `EntityManagerFactory` を渡す形に書き換える
3. 複数のデータベースを使い分けるなどの理由でファクトリーを差し替えている場合は、ファクトリーごとに別のリーダー/ライターを定義する

基本の書き換えは次のとおりです。

```java
// 変更前: 5.x系までの書き方（引数なしで生成し、setterで設定する）
JpaItemWriter<Foo> writer = new JpaItemWriter<>();
writer.setEntityManagerFactory(emf);

// 変更後: コンストラクタで渡す
JpaItemWriter<Foo> writer = new JpaItemWriter<>(emf);
```

手順3のようにファクトリーを差し替えている場合は、次のように書き換えます。

```java
// 変更前: 生成後にsetterで差し替える
JpaItemWriter<Foo> writer = new JpaItemWriter<>(factoryA);
writer.setEntityManagerFactory(factoryB);

// 変更後: ファクトリーごとにインスタンスを定義する
JpaItemWriter<Foo> writerA = new JpaItemWriter<>(factoryA);
JpaItemWriter<Foo> writerB = new JpaItemWriter<>(factoryB);
```

※ 上記のコードは、説明用に作成した例です。
