## 課題概要

メタデータテーブル作成スクリプトのパスを文字列で直書きせず、Spring Batchが提供する定義を参照できるようにして、タイプミスを防ぎたいという機能追加の要望です（[Issue #4586](https://github.com/spring-projects/spring-batch/issues/4586)）。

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

```plantuml
@startuml
start
if (スクリプトのパスの指定方法) then (文字列の直書き)
  :パスを手入力する;
  :コンパイル
(パスの誤りは検出されない);
else (定数を参照)
  :DatabaseResource.SCHEMA_H2 を指定する;
  :コンパイル
(定数名の誤りを検出できる);
endif
:EmbeddedDatabaseBuilder がスクリプトを実行する;
:メタデータテーブルが作成される;
stop
@enduml
```

## 原因

スクリプトの場所を参照するための公開された定数などがなく、利用者がパスを文字列で直書きしていたためです。Spring Batch本体の `CoreRuntimeHints` やテストコードでも、同じパスが個別に直書きされていました。

既存機能の不具合ではなく、使い勝手と保守性に関する課題です。

## 対応方針

### issueで示された2つの案

- **当初案**: `DatabaseResource` にstatic変数を定義する案です。まずH2で対応し、承認されれば他のデータベースにも広げたいとされています。
- **コメントでの案（2025-11-14）**: `DatabaseResource` を新設する代わりに、既存の `DatabaseType` に `productSchema` フィールドを追加する案です。`DatabaseType` はサポート対象のデータベースを表すenumで、既存の `productName` の隣に置くことが想定されています。データベースとスキーマの情報が1か所に集約され、使いやすく保守も容易になることが理由です。

| 観点 | 当初案（`DatabaseResource`） | コメントでの案（`DatabaseType`） |
|---|---|---|
| 定義場所 | 新規クラスの定数 | 既存enumの新しいフィールド |
| 参照方法 | `DatabaseResource.SCHEMA_H2` | 入力からは不明 |
| 対象データベース | diffではH2のみ | サポート対象のデータベースを想定 |
| 入力で確認できる状態 | [PR #4587](https://github.com/spring-projects/spring-batch/pull/4587) のdiffに実装あり | コメントでの提案のみ |

### diff（PR #4587）の変更内容

- **定数の新設**: `DatabaseResource` クラスを追加し、作成用スクリプトのパス `SCHEMA_H2` と、削除用スクリプトのパス `SCHEMA_DROP_H2` を定義しています。
- **本体側の参照変更**: `CoreRuntimeHints` で、H2用スクリプトのリソースヒント登録を直書きから `DatabaseResource.SCHEMA_H2` に変更しています。`CoreRuntimeHints` は、GraalVMネイティブイメージの実行時に必要なリソースなどを、AOT（事前）処理向けに登録するクラスです。
- **テストの変更**: H2を使う4つのテストクラスで、直書きのパスを定数に置き換えています。

なお、`CoreRuntimeHints` のH2用パターンは、この変更で先頭にスラッシュが付きます（`org/...` から `/org/...`）。Derbyなど他のデータベースの行は、スラッシュなしの直書きのままです。この差が動作に影響するかは、入力からは判断できません。

### issueとdiffの齟齬

**issueのタイトルおよびコメントでの案と、diffの内容は一致していません。**

- タイトルとコメントは `DatabaseType` への追加を示していますが、diffは `DatabaseResource` の新設であり、`DatabaseType` の変更を含みません。
- diffの元であるPR #4587は2024年5月に作成されたもので、`DatabaseType` への集約を提案したコメントより前のものです。タイトルからは `DatabaseType` に追加する形で最終的に実装された可能性も考えられますが、これは推測であり、最終的な実装は入力からは確認できません。

### 業務への影響

関係するのは、`addScript` などでスクリプトのパスを直書きしている `DataSource` の設定です。diffにSQLスクリプト自体の変更は含まれておらず、テーブル定義を変える内容ではありません。

直書きを置き換える場合は、上記の齟齬があるため `DatabaseResource` が使えるとは限りません。使用するバージョンの `DatabaseType` のAPIを先に確認してください。
