*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 22:56:51に生成されました。*

# reader/writerの名前のデフォルトをbean名にする

## 課題概要

`FlatFileItemReaderBuilder` などのビルダーで reader を作るとき、`.name(...)` を省略すると例外が発生し、beanの生成に失敗します。[Issue [#5149](https://github.com/spring-projects/spring-batch/issues/5149)](https://github.com/spring-projects/spring-batch/issues/5149) は、名前を明示しない場合にSpringのbean名をデフォルトとして使えるようにする改善要望です（マイルストーンは 6.1.0-M2）。

アサーションが削除されたビルダーでは、`.name(...)` を省略しても例外になりません。ただし、稼働中のジョブから既存の `.name(...)` を外すと、リスタートに影響するおそれがあります。

`saveState` が `true` で名前が未指定の場合、次の例外になります。

```
Caused by: org.springframework.beans.BeanInstantiationException: Failed to instantiate [org.springframework.batch.infrastructure.item.file.FlatFileItemReader]: Factory method 'reader' threw exception with message: A name is required when saveState is set to true.
```

一方、`StepBuilder` と `JobBuilder` は名前を指定せずに使用できます。起票者は、Spring Batchのデフォルトがresourceless（ジョブの実行情報をデータベースなどに永続化しない構成）になった今、reader/writerの名前にも妥当なデフォルトがあるとよい、と提案しています。

なお、issue 本文には `FlatFileItemBuilder` とありますが、例外メッセージと diff の内容から `FlatFileItemReaderBuilder` を指すとみられます。

### 用語の補足

以下は、読み進めるための一般的な補足です（`ItemStreamSupport` の説明は issue のコメントに基づきます）。

| 用語 | 補足 |
|---|---|
| `saveState` と名前 | `saveState` は、読み取り件数などの進捗を `ExecutionContext` に保存するかどうかの設定です。名前は保存時のキーの一部になり、複数の reader の状態を区別する役割を持ちます。名前が `reader` なら、読み取り件数は `reader.read.count` のようなキーで保存されます。 |
| `BeanNameAware` | Springコンテナが、beanの生成後に `setBeanName(String)` を呼び出してbean名を伝えるためのインターフェースです。 |
| `ItemStreamSupport` | フレームワーク内のすべての `ItemStreamReader`／`ItemStreamWriter` に共通する祖先クラスで、名前の管理を担います。 |

## 原因

メンテナーのコメントによると、デフォルト名を決める仕組みはすでに存在しています。問題は、**ビルダー独自のチェックが、その仕組みより先に実行されること**です。

- `ItemStreamSupport` は `BeanNameAware` を実装済みです。コンストラクタで短いクラス名をデフォルト名に設定し、`setBeanName(String)` でbean名に置き換えます（6.0で追加）。
- 一部のビルダーは、これとは別に `Assert.hasText(name, "A name is required when saveState is set to true")` という名前必須のチェック（アサーション）を持っています。
- アサーションの対象はビルダー自身の `name` フィールドで、`.name(...)` を呼ばない限り `null` です。reader/writer の構築前にアサーションで確認するため、デフォルト名が設定される機会がありません。

`.name(...)` を省略した場合の流れを、変更前後で比べると次のとおりです。

```plantuml
@startuml
participant "Springコンテナ" as C
participant "@Beanメソッド" as U
participant "ビルダー" as B
participant "reader" as R

== 変更前（saveState = true、名前は未指定） ==
C -> U : beanの生成を開始
U -> B : build()
B -> B : nameをアサーションで確認（null）
B --> U : 例外「A name is required ...」
U --> C : beanの生成に失敗

== 変更後（アサーションを削除） ==
C -> U : beanの生成を開始
U -> B : build()
B -> R : 生成
note right of R : コンストラクタで\n短いクラス名をデフォルトに設定
B --> U : reader
U --> C : reader
C -> R : setBeanName(bean名)
note right of R : デフォルト名を\nbean名で置き換え
@enduml
```

## 対応方針

### issue で示された方針

メンテナーは、影響を受けるビルダーから**冗長なアサーションを削除するだけでよく**、新しいインターフェースの実装は不要だとしています。

### diff の変更内容

[PR [#5153](https://github.com/spring-projects/spring-batch/issues/5153)](https://github.com/spring-projects/spring-batch/pull/5153) の diff で確認できる変更は次のとおりです。利用者に効くのは、1行目のアサーション削除です。

| 変更内容 | 対象 |
|---|---|
| `build()` から名前必須のアサーションを削除（13ビルダー） | `MongoCursorItemReaderBuilder`、`MongoPagingItemReaderBuilder`、`RepositoryItemReaderBuilder`、`JdbcCursorItemReaderBuilder`、`JdbcPagingItemReaderBuilder`、`JpaCursorItemReaderBuilder`、`JpaPagingItemReaderBuilder`、`FlatFileItemReaderBuilder`、`MultiResourceItemReaderBuilder`、`JsonItemReaderBuilder`、`KafkaItemReaderBuilder`、`MappingLdifReaderBuilder`、`StaxEventItemReaderBuilder` |
| `build()` から `reader.setName(this.name)` の呼び出しを削除（1ビルダー） | `LdifReaderBuilder` |
| クラス宣言に `BeanNameAware` の実装を追加（14 reader） | 上記13ビルダーに対応する reader（`MongoCursorItemReader`、`MongoPagingItemReader`、`RepositoryItemReader`、`JdbcCursorItemReader`、`JdbcPagingItemReader`、`JpaCursorItemReader`、`JpaPagingItemReader` など）と `LdifReader`（計14クラス） |

テストでは、名前がない場合に例外となることを確かめるケースが削除・変更されています。bean名がデフォルトになることを確かめる新規テストは、確認できる範囲にはありません。

### issue の方針と diff の違い

この PR は2025-12-09のもので、上記の方針を示したメンテナーのコメント（2026-09-16）より前に作られています。そのため、diff がそのまま最終的な修正になったかは、入力情報からは判断できません。また、参照できた diff はテストコードの途中までです。そのうえで、次の違いがあります。

- **`BeanNameAware` の追加**：コメントでは不要とされていますが、diff では14の reader に追加されています。コメントの説明どおりなら `ItemStreamSupport` から継承済みのため、冗長な宣言です。
- **`LdifReaderBuilder` の変更**：削除されたのはアサーションではなく、指定された名前を reader に渡す処理です。diff を見る限り、`.name(...)` の指定が `LdifReader` に反映されなくなる可能性があります。意図した変更かは不明です。使用している場合は、指定した名前が reader に反映されるかを更新後に確認してください。
- **`StoredProcedureItemReaderBuilder` の扱い**：テストからは名前必須の検証が消えていますが、本体の変更は diff に見当たりません。アサーションが残っているかは不明です。省略できると確認できるまでは、`.name(...)` を付けておいてください。
- **writer 系の扱い**：issue は writer も対象に挙げていますが、diff で確認できる本体の変更は reader 系だけです。

### 利用者への影響

アサーションが削除されたビルダーでは、`saveState` が `true` でも `.name(...)` の省略による例外は発生しなくなります。issue の説明に基づくと、省略時の名前は次のように決まります。

| 使い方 | 名前 |
|---|---|
| 名前は未指定、Springのbeanとして公開 | bean名 |
| 名前は未指定、beanにせず直接生成 | 短いクラス名（`setBeanName` が呼ばれないため） |
| `.name(...)` で明示 | 指定した名前（issue の要望。bean名との優先関係は未確認） |

`.name(...)` と bean名が異なる reader は、更新後に検証環境で実行し、`ExecutionContext` のキーが従来の名前のままかを確認してください。

以下は issue の記載ではなく、一般的な注意点です。

- 既存ジョブから `.name(...)` を外すと、`ExecutionContext` のキーが変わる可能性があります。変更前に失敗した実行をリスタートすると、保存済みの位置を引き継げないおそれがあるため、稼働中のジョブでは既存の名前を維持するのが安全です。
- 名前を省略している場合は、bean名（`@Bean` メソッド名など）の変更でも同じ影響が起こりえます。
- 同じクラスの reader を、beanにせず名前も付けずに1つのステップで複数使うと、名前が重複して状態が混ざるおそれがあります。この場合は明示的に名前を付けてください。
