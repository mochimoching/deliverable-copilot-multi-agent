*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:13:04に生成されました。*

# Spring Batch 6.xにおける保存時と取得時のJobParameterの型の扱いの不整合

## 課題概要

Spring Batch 6.0.4で、プリミティブ型（`long`など）を型に指定したジョブパラメータは、**DBに保存できるのに読み戻せない**というバグです。読み取り時に`ClassNotFoundException: long`が発生し、前回のジョブ実行を取得できなくなります。

- 対象Issue: [#5455](https://github.com/spring-projects/spring-batch/issues/5455)
- ラベル: `type: bug`、`in: core`、`for: backport-to-6.0.x`
- マイルストーン: 6.1.0-M2

### 発生条件

報告されたのは、Kotlinで次のようにジョブパラメータを組み立てたケースです。

```kotlin
JobParametersBuilder()
    .addJobParameter(
        "timestamp",
        System.currentTimeMillis(),
        Long::class.java
    )
    .toJobParameters()
```

Kotlinの`Long::class.java`は、Javaの`Long.class`ではなく`long.class`に当たります。Javaでも`addJobParameter("timestamp", value, long.class)`のようにプリミティブ型の`Class`を渡すと同じ条件になります。`Long.class`を渡した場合は該当しません。

デバッグ時の`JobParameter`は`type=long`と表示されており、ラッパー型の`java.lang.Long`ではなく、プリミティブ型の`long`が型として渡っています。

> **補足: `long.class`と`Long.class`の違い**
> `long.class`と`Long.class`は別の`Class`オブジェクトで、`getName()`の結果もそれぞれ`long`と`java.lang.Long`になります。

その結果、`BATCH_JOB_EXECUTION_PARAMS`テーブルには次のような行が保存されます。このテーブルはジョブ実行ごとのパラメータを保持し、`PARAMETER_TYPE`列の型名は、読み取り時に値を元の型へ戻すために使われます。

| JOB_EXECUTION_ID | PARAMETER_NAME | PARAMETER_TYPE | PARAMETER_VALUE |
|---|---|---|---|
| 60647 | timestamp | long | 1783593900136 |

### 保存から読み取り失敗までの流れ

```plantuml
@startuml
participant "アプリケーション" as App
participant "JobRepository" as Repo
participant "JdbcJobExecutionDao" as Dao
database "BATCH_JOB_EXECUTION_PARAMS" as DB

== ジョブ起動時（保存） ==
App -> Repo : type=long のパラメータでジョブを実行
Repo -> Dao : ジョブ実行を保存
Dao -> DB : PARAMETER_TYPE = "long" を書き込む
note right of Dao : 保存は成功する

== 前回のジョブ実行の参照時（読み取り） ==
App -> Repo : getLastJobExecution(...)
Repo -> Dao : getJobParameters(...)
Dao -> DB : パラメータを検索
DB --> Dao : PARAMETER_TYPE = "long"
Dao -> Dao : Class.forName("long")
Dao --> App : RuntimeException\n(ClassNotFoundException: long)
@enduml
```

### 業務への影響

- `JobRepository#getLastJobExecution(...)`などで最新のジョブ実行を参照すると失敗します。報告者のアプリケーションは起動時にこれを参照するため、**起動自体が失敗**しています。
- 古いバージョンから引き継いだメタデータに限った問題ではありません。失敗した行は、Spring Batch 6.0.4自体が書き込んだものです。
- `PARAMETER_TYPE`列に`long`や`int`などのプリミティブ型名があれば、該当する可能性があります。次のSQLで確認できます。

```sql
SELECT DISTINCT PARAMETER_TYPE FROM BATCH_JOB_EXECUTION_PARAMS;
```

## 原因

型名の**保存方法と読み取り方法が対応していない**ことが原因です。

- **保存側**: `JdbcJobExecutionDao`の`insertParameter`が、型を`type.getName()`で文字列にして保存します。`long.class`の場合は`"long"`になります。
- **読み取り側**: `JdbcJobExecutionDao`の`getJobParameters`が、保存された文字列を`Class.forName(...)`で`Class`に戻します。`Class.forName(...)`はプリミティブ型の名前を解決できないため、`ClassNotFoundException`が発生し、`RuntimeException`に包まれてスローされます。

| パラメータの型 | 保存される`PARAMETER_TYPE` | `Class.forName(...)`での読み取り |
|---|---|---|
| `java.lang.Long` | `java.lang.Long` | 成功 |
| `long` | `long` | `ClassNotFoundException` |

保存側の動作は、Issueのコメントの説明に基づきます。

## 対応方針

[PR [#5456](https://github.com/spring-projects/spring-batch/issues/5456)](https://github.com/spring-projects/spring-batch/pull/5456)で、型名の解決を`Class.forName(...)`からSpring Frameworkの`ClassUtils.forName(..., null)`に置き換えています。`ClassUtils.forName`は、通常のクラス名に加えて`long`、`int`、`boolean`などのプリミティブ型名も解決できるユーティリティです。第2引数はクラスローダーで、`null`の場合はデフォルトのクラスローダーが使われます。

```java
// 修正前
parameterType = Class.forName(rs.getString("PARAMETER_TYPE"));
// 修正後
parameterType = ClassUtils.forName(rs.getString("PARAMETER_TYPE"), null);
```

### 修正箇所

報告された`JdbcJobExecutionDao`だけでなく、型名の文字列から`Class`を復元している他の4クラスにも同じ置き換えを行っています。これにより、DBからの読み取り以外でも、型名に`long`などを指定できるようになります。

| クラス | 関係する場面 | 型名の読み取り元 |
|---|---|---|
| `JdbcJobExecutionDao` | 過去のジョブ実行のパラメータをDBから読み取るとき | `PARAMETER_TYPE`列（Issueで報告された箇所） |
| `DefaultJobParametersConverter` | `値,型名`形式の文字列でジョブパラメータを渡すとき | 文字列表現のジョブパラメータ |
| `JsonJobParametersConverter` | JSON形式でジョブパラメータを渡すとき | JSON表現のジョブパラメータ |
| `Jackson2ExecutionContextStringSerializer` | Jackson 2で保存した`ExecutionContext`に`JobParameter`が含まれ、それを読み戻すとき | JSON内の`JobParameter`の型 |
| `JobParameterConverter` | MongoDBをジョブリポジトリに使い、保存済みのジョブパラメータを読み戻すとき | 永続化用`JobParameter`の型 |

テストでは、`JsonJobParametersConverterTests`に`testDecodePrimitiveType`が追加され、`"type":"long"`のJSONを`long.class`として復元できることを確認しています。JDBC経由で保存と読み取りを往復するテストは、このdiffには含まれていません。

### 保存形式と既存データへの影響

Issueでは次の2案が示されていました。diffは読み取り側だけを変更しているため、**選択肢2に当たる修正**です。

| 案 | 内容 | 採否 |
|---|---|---|
| 選択肢1 | `java.lang.Long`のような完全修飾型名で保存する | 不採用 |
| 選択肢2 | `long`のまま保存し、読み取り側でプリミティブ型名を正しく扱う | 採用 |

保存形式は変わらないため、すでに`PARAMETER_TYPE = long`で保存された行も、修正版では型を解決でき、データの書き換えは不要と考えられます（diffの内容からの推測で、Issueに明記された説明ではありません）。

### 提供バージョン

- マイルストーンは6.1.0-M2です。
- 6.0.x系については、メンテナーが2026-08-26のコメントで、今後リリースされるv6.0.6で利用可能になると回答しています。

該当する場合に取るべき行動は次のとおりです。

- **更新する**: 6.0.x系の利用者は、修正が入る予定の6.0.6以降への更新を検討してください。
- **更新までの対処**: 型に`Long.class`（Kotlinでは`Long::class.javaObjectType`）を指定すれば、新しい行は`java.lang.Long`で保存されます。
- **既存の行への注意**: すでに`long`で保存された行は、修正版に更新するまで読み取りに失敗します。

「更新までの対処」と「既存の行への注意」はIssueに記載がなく、原因から導いた内容です。

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: 6.0.4（報告されたバージョン。他のバージョンが影響を受けるかは、入力情報からは特定できません）
- **バグが発生したコミット**: Issueとdiffにはバグが混入したコミットの記載がなく、特定できないため、リンクは記載していません
