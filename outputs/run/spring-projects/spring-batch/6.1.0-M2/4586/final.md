*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 13:29:57に生成されました。*

# メタデータテーブルの文字列パスのタイプミスを防ぐため、DatabaseTypeにスキーマの場所を追加

## 課題概要

メタデータテーブル作成スクリプトのパスを、文字列の直書きではなく定数などで参照できるようにしたい、という機能追加の要望です（[Issue [#4586](https://github.com/spring-projects/spring-batch/issues/4586)](https://github.com/spring-projects/spring-batch/issues/4586)）。目的は、パスのタイプミスを防ぐことです。

**メタデータテーブルとは**: ジョブやステップの実行状態・実行履歴を保存するテーブルです。Spring Batchは、データベースごとの作成スクリプト（`schema-h2.sql` など）を `spring-batch-core` に同梱しています。

issue作成者は [#4252](https://github.com/spring-projects/spring-batch/issues/4252) をきっかけに、Spring Boot 3.0 / Spring Batch 5.0でインメモリデータベースを使う場合、`addScript` でこのスクリプトを指定する必要があると気づきました。`addScript` は、組み込みデータベースを構築する `EmbeddedDatabaseBuilder` のメソッドで、初期化時に実行するSQLスクリプトを追加します。

**現状（AS-IS）**: パスを文字列で直書きする

```java
@Bean
public DataSource dataSource() {
    return new EmbeddedDatabaseBuilder()
        .addScript("/org/springframework/batch/core/schema-h2.sql")
        .build();
}
```

**issue作成時の提案（TO-BE）**: 定数を参照する

```java
@Bean
public DataSource dataSource() {
    return new EmbeddedDatabaseBuilder()
        .addScript(DatabaseResource.SCHEMA_H2)
        .build();
}
```

文字列の直書きでは、パスを間違えてもコンパイルは通るため、実行するまで誤りに気づけません。定数であれば、定数名の誤りをコンパイル時に検出でき、IDEの補完も使えます。

## 原因

スクリプトの場所を参照するための公開された定数などがなく、利用者がパスを文字列で直書きしていたためです。Spring Batch本体の `CoreRuntimeHints` やテストコードでも、同じパスが個別に直書きされていました。

既存機能の不具合ではなく、使い勝手と保守性に関する課題です。

## 対応方針

### issueで示された2つの案

- **当初案**: `DatabaseResource` にstatic変数を定義する案です。まずH2で対応し、承認されれば他のデータベースにも広げたいとされています。この案は、[PR [#4587](https://github.com/spring-projects/spring-batch/issues/4587)](https://github.com/spring-projects/spring-batch/pull/4587) のdiffに実装があります。
- **コメントでの案（2025-11-14）**: `DatabaseResource` を新設する代わりに、既存の `DatabaseType` に `productSchema` フィールドを追加する案です。`DatabaseType` はサポート対象のデータベースを表すenumで、既存の `productName` の隣に置くことが想定されています。データベースとスキーマの情報が1か所に集約され、使いやすく保守も容易になることが理由です。この案はコメントでの提案のみで、対応するコードはdiffにありません。

### diff（PR [#4587](https://github.com/spring-projects/spring-batch/issues/4587)）の変更内容

- **定数の新設**: `DatabaseResource` クラスを追加し、作成用スクリプトのパス `SCHEMA_H2` と、削除用スクリプトのパス `SCHEMA_DROP_H2` を定義しています。
- **本体側の参照変更**: `CoreRuntimeHints` で、H2用スクリプトのリソースヒント（ネイティブイメージに含めるファイルを指定する情報）の登録を、直書きから `DatabaseResource.SCHEMA_H2` に変更しています。`CoreRuntimeHints` は、GraalVMネイティブイメージの実行時に必要なリソースなどを、AOT（事前）処理向けに登録するクラスです。通常のJVMで動かす場合、この登録は関係しません。
- **テストの変更**: H2を使う4つのテストクラスで、直書きのパスを定数に置き換えています。

**ネイティブイメージを使う場合の注意**: この変更では、`CoreRuntimeHints` のH2用だけ登録パスの先頭に `/` が付きます。そのため、ネイティブイメージでスクリプトが読み込めるか確認が必要です。

### issueとdiffの食い違い

**issueのタイトルおよびコメントでの案と、diffの内容は一致していません。**

- タイトルとコメントは `DatabaseType` への追加を示していますが、diffは `DatabaseResource` の新設であり、`DatabaseType` の変更を含みません。
- diffの元であるPR #4587は2024年5月に作成されたもので、`DatabaseType` への集約を提案したコメントより前のものです。タイトルからは、最終的に `DatabaseType` へ追加された可能性があります。ただし、これは推測です。最終的な実装は、issueとPR #4587のdiffからは確認できません。

### 業務への影響

- **対象**: `addScript` などでスクリプトのパスを直書きしている `DataSource` の設定です。
- **既存の直書き**: diffではSQLスクリプトの変更も移動もありません。そのため、diffの範囲では、既存の直書きを急いで直す必要はありません。
- **置き換えを検討する場合**: issueのマイルストーンは6.1.0-M2です。6.1.0-M2以降の `DatabaseType` に、`productSchema` 相当の項目があるかを確認してください。

diffはテーブル定義を変える内容ではありません。また、上記の食い違いがあるため、置き換え先として `DatabaseResource` が使えるとは限りません。
