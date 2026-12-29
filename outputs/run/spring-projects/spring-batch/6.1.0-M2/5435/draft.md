## 課題概要

Spring Boot 4.1 と MongoDB を組み合わせた Spring Batch アプリケーションで、GraalVM ネイティブイメージのコンパイルが失敗する、という報告です。MongoDB にジョブの実行情報を保存するためのクラスとスキーマファイルについて、GraalVM 向けのランタイムヒントが Spring Batch 側で登録されていませんでした。

影響を受けるのは、**MongoDB のジョブリポジトリを GraalVM ネイティブイメージで使う構成**です。

**用語の補足**

- **GraalVM ネイティブイメージ**: Java アプリケーションを事前にコンパイルし、単体で動く実行ファイルにする仕組みです。ビルド時の解析で到達可能と判断されたコードだけが含まれるため、リフレクションの対象やクラスパス上のリソースは、原則として事前に指定しておく必要があります。
- **ランタイムヒント**: 上記の指定を Spring の API で記述したものです。`RuntimeHintsRegistrar` を実装したクラスで登録します。
- **`CoreRuntimeHints`**: Spring Batch コアが必要とするランタイムヒントをまとめて登録するクラスです。
- **永続化モデル**: `org.springframework.batch.core.repository.persistence` パッケージにある、MongoDB への保存用のクラスです。`JobExecution` や `StepExecution` など、普段ジョブの実装で使うドメインクラスと同じ名前のものがありますが、別のクラスです。

**不足していたヒント**

| 種類 | 対象 |
|---|---|
| リフレクション | 永続化モデルの `JobInstance`、`JobExecution`、`StepExecution`、`ExecutionContext`、`ExitStatus`、`JobParameter` |
| リソース | `org/springframework/batch/core/` 配下の `schema-mongodb.jsonl`、`schema-mongodb.js`、`schema-drop-mongodb.jsonl`、`schema-drop-mongodb.js` |

報告者は、これらを登録する `RuntimeHintsRegistrar` をアプリケーション側に自作したところ、動作するようだと述べています。なお、issue にはエラーログの記載がなく、具体的にどの処理で失敗したかは分かりません。

修正前後の違いは次のとおりです。

```plantuml
@startuml
title MongoDB 用ランタイムヒントの登録（修正前後の比較）
participant "ネイティブイメージの\nビルド処理" as Build
participant "CoreRuntimeHints" as Core
participant "RuntimeHints" as Hints

== 修正前 ==
Build -> Core : registerHints()
Core -> Hints : RDB 用スキーマなどを登録
note right of Hints
  MongoDB 用のスキーマと
  永続化モデルのヒントがない
end note

== 修正後 ==
Build -> Core : registerHints()
Core -> Hints : RDB 用スキーマなどを登録
Core -> Hints : MongoDB 用スキーマ4件を登録
Core -> Hints : 永続化モデル6クラスを登録
note right of Hints
  MongoDB 構成に必要な
  ヒントが追加される
end note
@enduml
```

## 原因

`CoreRuntimeHints` の `registerHints` メソッドに、MongoDB 用のスキーマファイルと永続化モデルクラスのヒントが含まれていなかったためです。

diff を見ると、`schema-postgresql.sql` や `schema-sqlserver.sql` などの RDB 用スキーマは以前から登録されていました。一方、MongoDB 用の登録はなく、利用者が自分でヒントを補う必要がありました。

## 対応方針

[#5441](https://github.com/spring-projects/spring-batch/issues/5441) で、`CoreRuntimeHints` に不足していたヒントを追加しています。変更はヒントの登録に限られ、バッチの処理ロジックは変わりません。

**変更内容**

- **リソースヒント**: `schema-mongodb` と `schema-drop-mongodb` の `.jsonl` と `.js`、計4ファイルを `registerPattern` で登録します。
- **リフレクションヒント**: 永続化モデル6クラスを `BindingReflectionHintsRegistrar` で登録します。これは、データとオブジェクトを相互に変換する対象の型について、フィールドやコンストラクタなど必要なリフレクションヒントをまとめて登録する Spring Framework のクラスです。
- **テスト**: `CoreRuntimeHintsTests` を新設し、4ファイルのリソースヒントと、6クラスのフィールドアクセスおよびコンストラクタ呼び出しのヒントが登録されることを検証します。実際にネイティブイメージをビルドするテストではありません。

**issue 本文と diff の差異**

対象のクラスとリソースは一致しており、大きな齟齬はありません。ただし、登録方法は報告者の回避策と異なります。

| 観点 | issue の回避策 | 実際の修正（diff） |
|---|---|---|
| リフレクション | `registerType` に `MemberCategory.values()` を渡し、全カテゴリを登録 | `BindingReflectionHintsRegistrar` でデータバインディングに必要なヒントを登録 |
| リソース | `ClassPathResource` の存在を確認してから `registerResource` で登録 | `registerPattern` でパスを直接指定 |

**利用者への影響**

- 同様の `RuntimeHintsRegistrar` を自作して回避している場合、修正を含むバージョンに上げれば不要になる見込みです。削除する際は、ネイティブイメージのビルドと動作を確認してください。
- 修正を含まないバージョンを使い続ける場合は、報告者と同様に自前でヒントを登録する方法が回避策の候補になります。

## バグの発生タイミング

- **バグの発生した Spring Batch のバージョン**: issue に明記されていません。手がかりとして、報告された構成が Spring Boot 4.1 であることと、`for: backport-to-6.0.x` ラベルが付いていることから、6.0.x 系も影響を受けると推測されます。
- **バグが発生したコミット**: issue と diff からは特定できないため、リンクは記載していません。

なお、修正側のマイルストーンは 6.1.0-M2 です。6.0.x 系へのバックポートが完了しているかどうかは、入力情報からは確認できません。
