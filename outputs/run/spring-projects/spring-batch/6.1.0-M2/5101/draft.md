## 課題概要

JPA用のアイテムリーダー `JpaPagingItemReader` とアイテムライター `JpaItemWriter` から、`setEntityManagerFactory` をなくそうという改善提案です（[#5101](https://github.com/spring-projects/spring-batch/issues/5101)、マイルストーン 6.1.0-M2）。

**`EntityManagerFactory` とは**: JPAの `EntityManager` を生成するファクトリーです。どのデータベースにどの設定で接続するかは、このファクトリーの構成で決まります。

両クラスには、`EntityManagerFactory` を引数に取るコンストラクタ（`@since 6.0`）があります。このコンストラクタは `Assert.notNull` で、渡された値が `null` でないことを検証します。一方で公開setterも残っているため、生成後にファクトリーを差し替えられる状態でした。

issueでは、次のように主張しています。

- コンストラクタが `null` でないファクトリーを受け取る前提なので、`entityManagerFactory` フィールドを `final` にし、対応するsetterを削除すべきである
- リーダー/ライターは、処理中に `entityManagerFactory` を変更すべきではない
- 別のファクトリーを使う必要があるなら、新しいリーダー/ライターを定義すべきである

**フィールドを `final` にする効果**: コンストラクタで設定した参照を、後から再代入できなくなります。生成後は常に同じファクトリーを使うことが、コンパイラによって保証されます。

変更前後の違いを図にすると、次のとおりです。

```plantuml
@startuml
title EntityManagerFactory の設定方法（変更前後）

participant "利用者のコード" as User
participant "JpaPagingItemReader /\nJpaItemWriter" as Item

== 変更前 ==
User -> Item : コンストラクタ(factoryA)
note right of Item : nullチェックあり
User -> Item : setEntityManagerFactory(factoryB)
note right of Item : nullチェックなしで\nfactoryBに差し替わる

== 変更後（diffの内容） ==
User -> Item : コンストラクタ(factoryA)
note right of Item : nullチェックあり\n以降はfactoryAで固定\n（setterなし）
@enduml
```

## 原因

不具合ではなく、APIの設計に一貫性がなかったことが変更の背景です。

- コンストラクタで `EntityManagerFactory` を必須にしているのに、フィールドが `final` ではなく、公開setterの `setEntityManagerFactory` も残っていた
- コンストラクタと違ってsetterには `null` チェックがなく、`null` でないという前提を後から崩せた

なお、このsetterによって実際に障害が起きたという報告は、issueには記載されていません。

## 対応方針

### 変更内容

[PR #5102](https://github.com/spring-projects/spring-batch/pull/5102) のdiffでは、`JpaItemWriter` と `JpaPagingItemReader` の両方で、`entityManagerFactory` フィールドを `final` にし、setterを削除しています。

| 対象クラス | 項目 | 変更前 | 変更後 |
|---|---|---|---|
| `JpaItemWriter` | `entityManagerFactory` フィールド | `private` | `private final` |
| `JpaItemWriter` | `setEntityManagerFactory` | あり | 削除（Javadocを含む） |
| `JpaPagingItemReader` | `entityManagerFactory` フィールド | `private` | `private final` |
| `JpaPagingItemReader` | `setEntityManagerFactory` | あり | 削除 |

これに合わせて、`JpaPagingItemReaderNamedQueryIntegrationTests` からもsetterの呼び出しが取り除かれています。

### issueとdiffの齟齬

「非推奨化」なのか「削除」なのかが、情報源によって異なります。

| 情報源 | setterの扱い |
|---|---|
| issueのタイトル・ラベル（`api: deprecation`） | 非推奨化 |
| issueの本文 | 削除 |
| PRのdiff | 削除（`@Deprecated` の付与はなし） |

最終的なリリースでsetterが削除されたのか、非推奨として残されたのかは、入力情報からは確認できません。アップグレード時には、使用するバージョンのAPIドキュメントやリリースノートを確認してください。

### 利用者への影響と対応

diffのとおりに取り込まれた場合、この2クラスの `setEntityManagerFactory` を直接呼んでいるコードはコンパイルエラーになります。非推奨化にとどまる場合でも、早めに次の対応をしておくと安全です。

1. `JpaPagingItemReader` と `JpaItemWriter` に対する `setEntityManagerFactory` の呼び出しを、プロジェクト内で検索する
2. 該当箇所を、コンストラクタで `EntityManagerFactory` を渡す形に書き換える
3. 複数のデータベースを使い分けるなどの理由でファクトリーを差し替えている場合は、ファクトリーごとに別のリーダー/ライターを定義する

```java
// 変更前: 生成後にsetterで差し替える
JpaItemWriter<Foo> writer = new JpaItemWriter<>(factoryA);
writer.setEntityManagerFactory(factoryB);

// 変更後: ファクトリーごとにインスタンスを定義する
JpaItemWriter<Foo> writerA = new JpaItemWriter<>(factoryA);
JpaItemWriter<Foo> writerB = new JpaItemWriter<>(factoryB);
```

※ 上記のコードは、説明用に作成した例です。
